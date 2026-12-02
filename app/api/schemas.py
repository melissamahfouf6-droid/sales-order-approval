import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.money import Currency, MoneyError, format_decimal, money, parse_decimal
from app.domain.pricing import LineInput


def _decimal(value: object) -> Decimal:
    try:
        return parse_decimal(value)
    except MoneyError as exc:
        raise ValueError(str(exc)) from exc


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=64)
    quantity: Decimal
    unit_price: Decimal
    unit_cost: Decimal
    discount_percent: Decimal = Decimal("0")
    tax_percent: Decimal = Decimal("0")

    @field_validator("quantity", "unit_price", "unit_cost", "discount_percent", "tax_percent", mode="before")
    @classmethod
    def decimals_only(cls, value: object) -> Decimal:
        return _decimal(value)

    @field_validator("quantity")
    @classmethod
    def positive_qty(cls, value: Decimal) -> Decimal:
        if value <= 0:
            raise ValueError("quantity must be greater than zero")
        return value

    @field_validator("unit_price", "unit_cost")
    @classmethod
    def non_negative(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("amount cannot be negative")
        return value

    @field_validator("discount_percent", "tax_percent")
    @classmethod
    def percent(cls, value: Decimal) -> Decimal:
        if value < 0 or value > 100:
            raise ValueError("percent must be between 0 and 100")
        return value

    def to_line(self) -> LineInput:
        return LineInput(
            sku=self.sku,
            quantity=self.quantity,
            unit_price=self.unit_price,
            unit_cost=self.unit_cost,
            discount_percent=self.discount_percent,
            tax_percent=self.tax_percent,
        )


class EvaluateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None = None
    customer_code: str | None = Field(default=None, min_length=1, max_length=64)
    currency: Currency
    as_of: datetime | None = None
    client_reference: str = Field(min_length=1, max_length=64)
    lines: list[LineIn] = Field(min_length=1)

    @field_validator("as_of")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("as_of must include a timezone")
        return value

    @model_validator(mode="after")
    def one_customer(self) -> "EvaluateIn":
        if self.customer_id is None and self.customer_code is None:
            raise ValueError("send customer_id or customer_code")
        if self.customer_id is not None and self.customer_code is not None:
            raise ValueError("send customer_id or customer_code, not both")
        return self


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=1000)


class LineOut(BaseModel):
    sku: str
    quantity: str
    unit_price: str
    unit_cost: str
    discount_percent: str
    tax_percent: str
    net: str
    tax: str
    total: str
    net_base: str
    tax_base: str
    total_base: str


class MoneyBag(BaseModel):
    net: str
    tax: str
    total: str


class OrderOut(BaseModel):
    id: uuid.UUID
    client_reference: str
    customer_id: uuid.UUID
    status: str
    required_tier: str
    risk_score: int
    risk_band: str
    currency: str
    base_currency: str
    fx_rate: str
    fx_effective_at: datetime
    original: MoneyBag
    base: MoneyBag
    lines: list[LineOut]
    replayed: bool = False


class AuditOut(BaseModel):
    id: uuid.UUID
    event_type: str
    actor_id: uuid.UUID | None
    actor_role: str
    reason: str | None
    payload: dict
    created_at: datetime


def _money(amount, currency: str) -> str:
    return format_decimal(money(amount, Currency(currency)))


def order_out(order, *, replayed: bool = False) -> OrderOut:
    lines = sorted(order.lines, key=lambda line: line.position)
    return OrderOut(
        id=order.id,
        client_reference=order.client_reference,
        customer_id=order.customer_id,
        status=order.status,
        required_tier=order.required_tier,
        risk_score=order.risk_score,
        risk_band=order.risk_band,
        currency=order.currency,
        base_currency=order.base_currency,
        fx_rate=format_decimal(order.fx_rate),
        fx_effective_at=order.fx_effective_at,
        original=MoneyBag(
            net=_money(order.original_net, order.currency),
            tax=_money(order.original_tax, order.currency),
            total=_money(order.original_total, order.currency),
        ),
        base=MoneyBag(
            net=_money(order.base_net, order.base_currency),
            tax=_money(order.base_tax, order.base_currency),
            total=_money(order.base_total, order.base_currency),
        ),
        lines=[
            LineOut(
                sku=line.sku,
                quantity=format_decimal(line.quantity),
                unit_price=_money(line.unit_price, order.currency),
                unit_cost=_money(line.unit_cost, order.currency),
                discount_percent=format_decimal(line.discount_percent),
                tax_percent=format_decimal(line.tax_percent),
                net=_money(line.net, order.currency),
                tax=_money(line.tax, order.currency),
                total=_money(line.total, order.currency),
                net_base=_money(line.net_base, order.base_currency),
                tax_base=_money(line.tax_base, order.base_currency),
                total_base=_money(line.total_base, order.base_currency),
            )
            for line in lines
        ],
        replayed=replayed,
    )
