"""Decimal money. Floats never enter this module."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum


class Currency(str, Enum):
    USD = "USD"
    EUR = "EUR"
    KWD = "KWD"
    TRY = "TRY"


# Minor units. KWD is fils (3). The others are cents (2).
SCALE: dict[Currency, int] = {
    Currency.USD: 2,
    Currency.EUR: 2,
    Currency.KWD: 3,
    Currency.TRY: 2,
}


class MoneyError(ValueError):
    pass


def parse_decimal(value: object) -> Decimal:
    """Accept strings and integers. Reject floats so binary fractions cannot sneak in."""
    if isinstance(value, float):
        raise MoneyError("send amounts as strings, not JSON numbers")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise MoneyError("amount must be finite")
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    if isinstance(value, str):
        try:
            parsed = Decimal(value)
        except Exception as exc:
            raise MoneyError("amount is not a decimal") from exc
        if not parsed.is_finite():
            raise MoneyError("amount must be finite")
        return parsed
    raise MoneyError("amount is not a decimal")


def quantum(currency: Currency) -> Decimal:
    return Decimal("1").scaleb(-SCALE[currency])


def money(amount: Decimal, currency: Currency) -> Decimal:
    """Round half up onto the currency's minor unit. 10.005 USD -> 10.01, 1.0005 KWD -> 1.001."""
    return amount.quantize(quantum(currency), rounding=ROUND_HALF_UP)


def to_base(amount: Decimal, rate: Decimal, base: Currency) -> Decimal:
    """Convert an already-rounded original amount. Does not touch `amount`."""
    return money(amount * rate, base)


def format_decimal(amount: Decimal) -> str:
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@dataclass(frozen=True)
class FxQuote:
    rate: Decimal
    effective_at: datetime
    source: str


def select_rate(quotes: list[FxQuote], as_of: datetime) -> FxQuote:
    """Latest quote whose effective time is at or before as_of. Ties keep the last one given."""
    eligible = [quote for quote in quotes if quote.effective_at <= as_of]
    if not eligible:
        raise MoneyError("no FX rate is effective at the requested time")
    return max(enumerate(eligible), key=lambda item: (item[1].effective_at, item[0]))[1]
