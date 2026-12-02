from decimal import Decimal

from app.domain.money import Currency
from app.domain.pricing import LineInput, price_order
from app.domain.workflow import Tier
from app.rules.defaults import DEFAULT_RULES
from app.rules.engine import CustomerFacts, RuleRow, assess


def rules(enabled=True) -> list[RuleRow]:
    return [
        RuleRow(
            code=row["code"],
            enabled=enabled and row["code"] != "disabled-never",
            tier=row["tier"],
            weight=row["weight"],
            parameters=row["parameters"],
        )
        for row in DEFAULT_RULES
    ]


def customer(**overrides) -> CustomerFacts:
    facts = dict(
        country_code="TR",
        risk_region="standard",
        credit_limit_base=Decimal("50000"),
        outstanding_base=Decimal("0"),
        overdue_base=Decimal("0"),
    )
    facts.update(overrides)
    return CustomerFacts(**facts)


def order(price="100.00", discount="0", cost="40.00", currency=Currency.USD, rate="1"):
    priced = price_order(
        [
            LineInput(
                sku="SKU",
                quantity=Decimal("1"),
                unit_price=Decimal(price),
                unit_cost=Decimal(cost),
                discount_percent=Decimal(discount),
                tax_percent=Decimal("0"),
            )
        ],
        currency,
        Decimal(rate),
        Currency.USD,
    )
    return priced


def test_clean_domestic_order_scores_zero():
    result = assess(order(), customer(), rules())
    assert result.score == 0
    assert result.tier is Tier.NONE
    assert result.hits == ()


def test_same_inputs_produce_the_same_score():
    left = assess(order(price="12000"), customer(), rules())
    right = assess(order(price="12000"), customer(), rules())
    assert left == right
    assert left.tier is Tier.FINANCE
    assert {hit.code for hit in left.hits} == {"high_value"}


def test_discount_tiers_and_negative_margin():
    mild = assess(order(discount="20"), customer(), rules())
    assert mild.tier is Tier.MANAGER
    assert mild.hits[0].code == "unusual_discount"
    assert mild.hits[0].weight == 20

    steep = assess(order(discount="50", cost="10"), customer(), rules())
    assert any(hit.tier is Tier.FINANCE and hit.code == "unusual_discount" and hit.weight == 40 for hit in steep.hits)

    loss = assess(order(price="50", cost="80"), customer(), rules())
    assert loss.tier is Tier.FINANCE
    assert loss.hits[0].code == "negative_margin"


def test_credit_overdue_and_region_flags():
    watch = assess(order(price="1000"), customer(credit_limit_base=Decimal("1000"), outstanding_base=Decimal("0")), rules())
    # exposure 1000 / limit 1000 = 1.0, which is the watch band, not a breach
    assert watch.tier is Tier.MANAGER
    assert watch.hits[0].code == "credit_utilization"

    breach = assess(order(price="1001"), customer(credit_limit_base=Decimal("1000")), rules())
    assert any(hit.code == "credit_utilization" and hit.tier is Tier.FINANCE for hit in breach.hits)

    late = assess(order(), customer(overdue_base=Decimal("10")), rules())
    assert any(hit.code == "overdue_balance" for hit in late.hits)

    foreign = assess(order(), customer(country_code="KW"), rules())
    assert foreign.tier is Tier.MANAGER
    assert foreign.hits[0].code == "cross_border"

    risky = assess(order(), customer(risk_region="high"), rules())
    assert risky.tier is Tier.FINANCE


def test_disabled_high_value_rule_does_not_score():
    configured = rules()
    configured = [
        RuleRow(rule.code, False if rule.code == "high_value" else True, rule.tier, rule.weight, rule.parameters)
        for rule in configured
    ]
    result = assess(order(price="99999"), customer(credit_limit_base=Decimal("5000000")), configured)
    assert result.score == 0
    assert result.tier is Tier.NONE
