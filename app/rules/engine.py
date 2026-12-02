"""Pure risk scoring. Same inputs and same rule rows always produce the same hits, in code order."""

from dataclasses import dataclass
from decimal import Decimal

from app.domain.money import format_decimal
from app.domain.pricing import PricedOrder
from app.domain.workflow import TIER_RANK, Tier


@dataclass(frozen=True)
class CustomerFacts:
    country_code: str
    risk_region: str
    credit_limit_base: Decimal
    outstanding_base: Decimal
    overdue_base: Decimal


@dataclass(frozen=True)
class RuleRow:
    code: str
    enabled: bool
    tier: str
    weight: int
    parameters: dict


@dataclass(frozen=True)
class RuleHit:
    code: str
    tier: Tier
    weight: int
    message: str
    details: dict


@dataclass(frozen=True)
class Assessment:
    score: int
    band: str
    tier: Tier
    hits: tuple[RuleHit, ...]


def _band(score: int) -> str:
    if score <= 0:
        return "low"
    if score <= 30:
        return "medium"
    return "high"


def _high_value(order: PricedOrder, _customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    threshold = Decimal(rule.parameters["threshold_base"])
    if order.total_base > threshold:
        return RuleHit(
            code=rule.code,
            tier=Tier.FINANCE,
            weight=rule.weight,
            message="Order total in base currency exceeds the high-value threshold.",
            details={
                "total_base": format_decimal(order.total_base),
                "threshold_base": format_decimal(threshold),
                "base_currency": order.base_currency.value,
            },
        )
    return None


def _discount(order: PricedOrder, _customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    manager_percent = Decimal(rule.parameters["manager_percent"])
    finance_percent = Decimal(rule.parameters["finance_percent"])
    worst = max(line.discount_percent for line in order.lines)
    sku = next(line.sku for line in order.lines if line.discount_percent == worst)
    if worst > finance_percent:
        return RuleHit(
            code=rule.code,
            tier=Tier.FINANCE,
            weight=int(rule.parameters["finance_weight"]),
            message="A line discount exceeds the finance threshold.",
            details={"sku": sku, "discount_percent": format_decimal(worst), "threshold_percent": format_decimal(finance_percent)},
        )
    if worst > manager_percent:
        return RuleHit(
            code=rule.code,
            tier=Tier.MANAGER,
            weight=rule.weight,
            message="A line discount exceeds the manager threshold.",
            details={"sku": sku, "discount_percent": format_decimal(worst), "threshold_percent": format_decimal(manager_percent)},
        )
    return None


def _negative_margin(order: PricedOrder, _customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    broken = [line for line in order.lines if line.negative_margin]
    if not broken:
        return None
    return RuleHit(
        code=rule.code,
        tier=Tier.FINANCE,
        weight=rule.weight,
        message="A line is priced below its cost.",
        details={
            "lines": [
                {
                    "sku": line.sku,
                    "net_unit": format_decimal(line.net_unit),
                    "unit_cost": format_decimal(line.unit_cost),
                    "currency": order.currency.value,
                }
                for line in broken
            ]
        },
    )


def _credit(order: PricedOrder, customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    manager_ratio = Decimal(rule.parameters["manager_ratio"])
    finance_ratio = Decimal(rule.parameters["finance_ratio"])
    exposure = customer.outstanding_base + customer.overdue_base + order.total_base
    if customer.credit_limit_base <= 0:
        ratio = None
    else:
        ratio = exposure / customer.credit_limit_base
    over_limit = ratio is None or ratio > finance_ratio
    over_watch = ratio is not None and ratio > manager_ratio
    if not over_limit and not over_watch:
        return None
    return RuleHit(
        code=rule.code,
        tier=Tier.FINANCE if over_limit else Tier.MANAGER,
        weight=int(rule.parameters["finance_weight"]) if over_limit else rule.weight,
        message="This order pushes the customer past the credit threshold.",
        details={
            "exposure_base": format_decimal(exposure),
            "credit_limit_base": format_decimal(customer.credit_limit_base),
            "utilization": None if ratio is None else format_decimal(ratio.quantize(Decimal("0.0001"))),
            "base_currency": order.base_currency.value,
        },
    )


def _overdue(order: PricedOrder, customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    threshold = Decimal(rule.parameters["threshold_base"])
    if customer.overdue_base > threshold:
        return RuleHit(
            code=rule.code,
            tier=Tier.FINANCE,
            weight=rule.weight,
            message="The customer has an overdue balance.",
            details={
                "overdue_base": format_decimal(customer.overdue_base),
                "threshold_base": format_decimal(threshold),
                "base_currency": order.base_currency.value,
            },
        )
    return None


def _cross_border(order: PricedOrder, customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    home = str(rule.parameters["home_country"]).upper()
    if customer.country_code.upper() != home:
        return RuleHit(
            code=rule.code,
            tier=Tier.MANAGER,
            weight=rule.weight,
            message="The customer is outside the home country.",
            details={"customer_country": customer.country_code.upper(), "home_country": home},
        )
    return None


def _high_risk(_order: PricedOrder, customer: CustomerFacts, rule: RuleRow) -> RuleHit | None:
    if customer.risk_region == "high":
        return RuleHit(
            code=rule.code,
            tier=Tier.FINANCE,
            weight=rule.weight,
            message="The customer is in a high-risk region.",
            details={"risk_region": customer.risk_region},
        )
    return None


HANDLERS = {
    "high_value": _high_value,
    "unusual_discount": _discount,
    "negative_margin": _negative_margin,
    "credit_utilization": _credit,
    "overdue_balance": _overdue,
    "cross_border": _cross_border,
    "high_risk_region": _high_risk,
}


class UnknownRule(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def assess(order: PricedOrder, customer: CustomerFacts, rules: list[RuleRow]) -> Assessment:
    hits: list[RuleHit] = []
    for rule in sorted(rules, key=lambda row: row.code):
        if not rule.enabled:
            continue
        try:
            handler = HANDLERS[rule.code]
        except KeyError as exc:
            raise UnknownRule(rule.code) from exc
        hit = handler(order, customer, rule)
        if hit is not None:
            hits.append(hit)
    tier = Tier.NONE
    for hit in hits:
        if TIER_RANK[hit.tier] > TIER_RANK[tier]:
            tier = hit.tier
    score = sum(hit.weight for hit in hits)
    return Assessment(score=score, band=_band(score), tier=tier, hits=tuple(hits))
