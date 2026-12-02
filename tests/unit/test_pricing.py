from decimal import Decimal

from app.domain.money import Currency
from app.domain.pricing import LineInput, price_order


def _line(price="1.00", tax="8.5", qty="1", discount="0", cost="0.40") -> LineInput:
    return LineInput(
        sku="SKU",
        quantity=Decimal(qty),
        unit_price=Decimal(price),
        unit_cost=Decimal(cost),
        discount_percent=Decimal(discount),
        tax_percent=Decimal(tax),
    )


def test_tax_is_rounded_per_line_then_summed():
    # 1.00 * 8.5% = 0.085 -> 0.09 each. Two lines = 0.18.
    # Tax on the combined net would be 2.00 * 8.5% = 0.17.
    priced = price_order([_line(), _line()], Currency.USD, Decimal("1"), Currency.USD)
    assert priced.lines[0].tax == Decimal("0.09")
    assert priced.tax == Decimal("0.18")
    assert priced.total == Decimal("2.18")


def test_kwd_keeps_three_decimal_places():
    priced = price_order([_line(price="10.125", tax="0", qty="3", cost="4")], Currency.KWD, Decimal("3.25"), Currency.USD)
    assert priced.lines[0].unit_price == Decimal("10.125")
    assert priced.total == Decimal("30.375")
    assert priced.total_base == Decimal("98.72")
    assert priced.lines[0].net == Decimal("30.375")
