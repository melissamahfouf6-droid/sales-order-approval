"""Evaluate, route, approve, and reject. Status is never taken from the client."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db.models import AuditEvent, Customer, FxRate, Order, OrderLine, RuleConfig, User
from app.domain.money import Currency, FxQuote, format_decimal, select_rate
from app.domain.pricing import LineInput, price_order
from app.domain.workflow import Status, Tier, TransitionError, approve, initial_status, reject
from app.rules.engine import CustomerFacts, RuleRow, UnknownRule, assess


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status = status
        self.code = code
        self.message = message
        super().__init__(message)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load_order(db: Session, order_id: uuid.UUID) -> Order:
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .options(selectinload(Order.lines), selectinload(Order.events))
    )
    if order is None:
        raise ServiceError(404, "not_found", "Order not found.")
    return order


def _audit(
    db: Session,
    order: Order,
    event_type: str,
    actor: User | None,
    role: str,
    reason: str | None,
    payload: dict,
) -> None:
    db.add(
        AuditEvent(
            order_id=order.id,
            event_type=event_type,
            actor_id=None if actor is None else actor.id,
            actor_role=role,
            reason=reason,
            payload=payload,
            created_at=_now(),
        )
    )


def _breakdown(order: Order) -> dict:
    return {
        "risk_score": order.risk_score,
        "risk_band": order.risk_band,
        "required_tier": order.required_tier,
        "currency": order.currency,
        "base_currency": order.base_currency,
        "original_total": format_decimal(order.original_total),
        "base_total": format_decimal(order.base_total),
        "fx_rate": format_decimal(order.fx_rate),
        "fx_effective_at": order.fx_effective_at.isoformat(),
    }


def evaluate_order(
    db: Session,
    actor: User,
    *,
    customer_id: uuid.UUID | None,
    customer_code: str | None,
    currency: Currency,
    as_of: datetime,
    client_reference: str,
    lines: list[LineInput],
) -> tuple[Order, bool]:
    existing = db.scalar(select(Order).where(Order.client_reference == client_reference))
    if existing is not None:
        return _load_order(db, existing.id), True

    if customer_id is not None:
        customer = db.get(Customer, customer_id)
    else:
        customer = db.scalar(select(Customer).where(Customer.code == customer_code))
    if customer is None:
        raise ServiceError(404, "not_found", "Customer not found.")

    base = Currency(get_settings().base_currency)
    quotes = db.scalars(
        select(FxRate)
        .where(FxRate.base_currency == base.value, FxRate.quote_currency == currency.value)
        .order_by(FxRate.effective_at, FxRate.id)
    ).all()
    quote_pairs = [
        (row, FxQuote(rate=row.rate, effective_at=row.effective_at, source=row.source)) for row in quotes
    ]
    try:
        chosen = select_rate([quote for _, quote in quote_pairs], as_of)
    except Exception as exc:
        raise ServiceError(422, "missing_fx_rate", str(exc)) from exc
    rate_row = next(row for row, quote in quote_pairs if quote is chosen)

    priced = price_order(lines, currency, chosen.rate, base)
    rule_rows = db.scalars(select(RuleConfig)).all()
    try:
        assessment = assess(
            priced,
            CustomerFacts(
                country_code=customer.country_code,
                risk_region=customer.risk_region,
                credit_limit_base=customer.credit_limit_base,
                outstanding_base=customer.outstanding_base,
                overdue_base=customer.overdue_base,
            ),
            [
                RuleRow(
                    code=row.code,
                    enabled=row.enabled,
                    tier=row.tier,
                    weight=row.weight,
                    parameters=row.parameters,
                )
                for row in rule_rows
            ],
        )
    except UnknownRule as exc:
        raise ServiceError(500, "unknown_rule", f"Rule {exc.code} has no implementation.") from exc

    status = initial_status(assessment.tier)
    now = _now()
    order = Order(
        client_reference=client_reference,
        customer_id=customer.id,
        created_by=actor.id,
        currency=currency.value,
        base_currency=base.value,
        fx_rate_id=rate_row.id,
        fx_rate=chosen.rate,
        fx_effective_at=chosen.effective_at,
        status=status.value,
        required_tier=assessment.tier.value,
        risk_score=assessment.score,
        risk_band=assessment.band,
        original_net=priced.net,
        original_tax=priced.tax,
        original_total=priced.total,
        base_net=priced.net_base,
        base_tax=priced.tax_base,
        base_total=priced.total_base,
        evaluated_at=now,
        as_of=as_of,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    for position, line in enumerate(priced.lines):
        db.add(
            OrderLine(
                order_id=order.id,
                position=position,
                sku=line.sku,
                quantity=line.quantity,
                unit_price=line.unit_price,
                unit_cost=line.unit_cost,
                discount_percent=line.discount_percent,
                tax_percent=line.tax_percent,
                net=line.net,
                tax=line.tax,
                total=line.total,
                net_base=line.net_base,
                tax_base=line.tax_base,
                total_base=line.total_base,
            )
        )
    hits = [
        {
            "code": hit.code,
            "tier": hit.tier.value,
            "weight": hit.weight,
            "message": hit.message,
            "details": hit.details,
        }
        for hit in assessment.hits
    ]
    _audit(
        db,
        order,
        "evaluated",
        actor,
        actor.role,
        None,
        {**_breakdown(order), "rules": hits, "from_status": Status.DRAFT.value, "to_status": status.value},
    )
    if status is Status.APPROVED:
        _audit(
            db,
            order,
            "auto_approved",
            actor,
            "system",
            "No rule required a reviewer.",
            {**_breakdown(order), "rules": hits},
        )
    db.flush()
    return _load_order(db, order.id), False


def decide(db: Session, actor: User, order_id: uuid.UUID, *, action: str, reason: str | None) -> Order:
    order = _load_order(db, order_id)
    status = Status(order.status)
    tier = Tier(order.required_tier)
    try:
        if action == "approve":
            nxt = approve(status, actor.role, tier)
            event = "escalated" if nxt is Status.PENDING_FINANCE else "approved"
        elif action == "reject":
            nxt = reject(status, actor.role)
            event = "rejected"
        else:
            raise ServiceError(400, "invalid_action", "Action must be approve or reject.")
    except TransitionError as exc:
        http = 403 if exc.code == "forbidden" else 409
        raise ServiceError(http, exc.code, exc.message) from exc

    previous = order.status
    order.status = nxt.value
    order.updated_at = _now()
    _audit(
        db,
        order,
        event,
        actor,
        actor.role,
        reason,
        {**_breakdown(order), "from_status": previous, "to_status": nxt.value},
    )
    db.flush()
    return _load_order(db, order.id)


def list_orders(db: Session) -> list[Order]:
    return list(db.scalars(select(Order).options(selectinload(Order.lines)).order_by(Order.evaluated_at.desc())).all())
