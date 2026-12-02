import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_actor
from app.api.schemas import AuditOut, DecisionIn, EvaluateIn, OrderOut, RejectIn, order_out
from app.db.models import AuditEvent, Order, User
from app.db.session import get_db
from app.services.orders import ServiceError, decide, evaluate_order, list_orders

router = APIRouter()


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(select(1))
    return {"status": "ok"}


@router.post("/orders/evaluate", response_model=OrderOut)
def evaluate(
    body: EvaluateIn,
    actor: User = Depends(get_actor),
    db: Session = Depends(get_db),
) -> OrderOut:
    if actor.role != "sales":
        raise ServiceError(403, "forbidden", "Only sales can submit an order for evaluation.")
    as_of = body.as_of if body.as_of is not None else datetime.now(timezone.utc)
    order, replayed = evaluate_order(
        db,
        actor,
        customer_id=body.customer_id,
        customer_code=body.customer_code,
        currency=body.currency,
        as_of=as_of,
        client_reference=body.client_reference,
        lines=[line.to_line() for line in body.lines],
    )
    db.commit()
    return order_out(order, replayed=replayed)


@router.get("/orders", response_model=list[OrderOut])
def orders(actor: User = Depends(get_actor), db: Session = Depends(get_db)) -> list[OrderOut]:
    del actor
    return [order_out(order) for order in list_orders(db)]


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, actor: User = Depends(get_actor), db: Session = Depends(get_db)) -> OrderOut:
    del actor
    order = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.lines)))
    if order is None:
        raise ServiceError(404, "not_found", "Order not found.")
    return order_out(order)


@router.get("/orders/{order_id}/audit", response_model=list[AuditOut])
def audit(order_id: uuid.UUID, actor: User = Depends(get_actor), db: Session = Depends(get_db)) -> list[AuditOut]:
    del actor
    if db.get(Order, order_id) is None:
        raise ServiceError(404, "not_found", "Order not found.")
    events = db.scalars(
        select(AuditEvent).where(AuditEvent.order_id == order_id).order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    return [
        AuditOut(
            id=event.id,
            event_type=event.event_type,
            actor_id=event.actor_id,
            actor_role=event.actor_role,
            reason=event.reason,
            payload=event.payload,
            created_at=event.created_at,
        )
        for event in events
    ]


@router.post("/orders/{order_id}/approve", response_model=OrderOut)
def approve(
    order_id: uuid.UUID,
    body: DecisionIn,
    actor: User = Depends(get_actor),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = decide(db, actor, order_id, action="approve", reason=body.reason)
    db.commit()
    return order_out(order)


@router.post("/orders/{order_id}/reject", response_model=OrderOut)
def reject(
    order_id: uuid.UUID,
    body: RejectIn,
    actor: User = Depends(get_actor),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = decide(db, actor, order_id, action="reject", reason=body.reason)
    db.commit()
    return order_out(order)
