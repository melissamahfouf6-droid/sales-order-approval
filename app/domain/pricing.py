"""Line pricing. Tax is rounded per line, then summed. Original amounts are never replaced by base amounts."""

from dataclasses import dataclass
from decimal import Decimal

from app.domain.money import Currency, money, to_base


@dataclass(frozen=True)
class LineInput:
    sku: str
    quantity: Decimal
    unit_price: Decimal
    unit_cost: Decimal
    discount_percent: Decimal
    tax_percent: Decimal


@dataclass(frozen=True)
class PricedLine:
    sku: str
    quantity: Decimal
    unit_price: Decimal
    unit_cost: Decimal
    discount_percent: Decimal
    tax_percent: Decimal
    net_unit: Decimal
    net: Decimal
    tax: Decimal
    total: Decimal
    net_base: Decimal
    tax_base: Decimal
    total_base: Decimal

    @property
    def negative_margin(self) -> bool:
        return self.net_unit < self.unit_cost


@dataclass(frozen=True)
class PricedOrder:
    currency: Currency
    base_currency: Currency
    fx_rate: Decimal
    lines: tuple[PricedLine, ...]
    net: Decimal
    tax: Decimal
    total: Decimal
    net_base: Decimal
    tax_base: Decimal
    total_base: Decimal


def price_order(
    lines: list[LineInput],
    currency: Currency,
    rate: Decimal,
    base_currency: Currency,
) -> PricedOrder:
    if not lines:
        raise ValueError("an order needs at least one line")
    priced: list[PricedLine] = []
    for line in lines:
        unit_price = money(line.unit_price, currency)
        unit_cost = money(line.unit_cost, currency)
        factor = Decimal("1") - (line.discount_percent / Decimal("100"))
        net_unit = money(unit_price * factor, currency)
        net = money(line.quantity * unit_price * factor, currency)
        tax = money(net * line.tax_percent / Decimal("100"), currency)
        total = net + tax
        priced.append(
            PricedLine(
                sku=line.sku,
                quantity=line.quantity,
                unit_price=unit_price,
                unit_cost=unit_cost,
                discount_percent=line.discount_percent,
                tax_percent=line.tax_percent,
                net_unit=net_unit,
                net=net,
                tax=tax,
                total=total,
                net_base=to_base(net, rate, base_currency),
                tax_base=to_base(tax, rate, base_currency),
                total_base=to_base(total, rate, base_currency),
            )
        )
    net = sum((line.net for line in priced), Decimal("0"))
    tax = sum((line.tax for line in priced), Decimal("0"))
    total = sum((line.total for line in priced), Decimal("0"))
    return PricedOrder(
        currency=currency,
        base_currency=base_currency,
        fx_rate=rate,
        lines=tuple(priced),
        net=net,
        tax=tax,
        total=total,
        net_base=sum((line.net_base for line in priced), Decimal("0")),
        tax_base=sum((line.tax_base for line in priced), Decimal("0")),
        total_base=sum((line.total_base for line in priced), Decimal("0")),
    )
