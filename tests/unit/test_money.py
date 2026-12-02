from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.domain.money import Currency, FxQuote, MoneyError, money, parse_decimal, select_rate, to_base


def test_usd_half_up_and_kwd_fils():
    assert money(Decimal("10.005"), Currency.USD) == Decimal("10.01")
    assert money(Decimal("10.004"), Currency.USD) == Decimal("10.00")
    assert money(Decimal("1.0005"), Currency.KWD) == Decimal("1.001")
    assert money(Decimal("1.0004"), Currency.KWD) == Decimal("1.000")


def test_conversion_does_not_replace_the_original_amount():
    original = Decimal("10.125")
    converted = to_base(original, Decimal("3.25"), Currency.USD)
    assert original == Decimal("10.125")
    assert converted == Decimal("32.91")


def test_floats_are_rejected():
    with pytest.raises(MoneyError):
        parse_decimal(10.1)


def test_rate_selection_uses_the_rate_in_force_at_as_of():
    january = datetime(2026, 1, 1, tzinfo=timezone.utc)
    june = datetime(2026, 6, 1, tzinfo=timezone.utc)
    quotes = [
        FxQuote(Decimal("1.08"), january, "seed"),
        FxQuote(Decimal("1.10"), june, "seed"),
    ]
    assert select_rate(quotes, datetime(2026, 3, 15, tzinfo=timezone.utc)).rate == Decimal("1.08")
    assert select_rate(quotes, datetime(2026, 7, 1, tzinfo=timezone.utc)).rate == Decimal("1.10")
    with pytest.raises(MoneyError):
        select_rate(quotes, datetime(2025, 12, 1, tzinfo=timezone.utc))
