"""Idempotent demo data. Safe to run on every boot."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Customer, FxRate, RuleConfig, User
from app.db import session as db_session
from app.domain.money import Currency
from app.domain.pricing import LineInput
from app.rules.defaults import DEFAULT_RULES
from app.services.orders import evaluate_order

AS_OF = datetime(2026, 3, 15, 9, 0, tzinfo=timezone.utc)
JAN = datetime(2026, 1, 1, tzinfo=timezone.utc)
JUN = datetime(2026, 6, 1, tzinfo=timezone.utc)


def seed() -> None:
    db_session.get_engine()
    assert db_session.SessionLocal is not None
    db = db_session.SessionLocal()
    try:
        if db.scalar(select(User.id)) is not None:
            return
        sales = User(
            id=uuid.uuid4(),
            email="sales@example.com",
            full_name="Selin Kaya",
            role="sales",
            token="sales-demo-token",
        )
        db.add_all(
            [
                sales,
                User(
                    id=uuid.uuid4(),
                    email="manager@example.com",
                    full_name="Emre Demir",
                    role="manager",
                    token="manager-demo-token",
                ),
                User(
                    id=uuid.uuid4(),
                    email="finance@example.com",
                    full_name="Amina El-Sayed",
                    role="finance",
                    token="finance-demo-token",
                ),
            ]
        )
        marmara = Customer(
            id=uuid.uuid4(),
            code="MARMARA",
            name="Marmara Textiles",
            country_code="TR",
            risk_region="standard",
            credit_limit_base=Decimal("50000.0000"),
            outstanding_base=Decimal("1000.0000"),
            overdue_base=Decimal("0.0000"),
        )
        gulf = Customer(
            id=uuid.uuid4(),
            code="GULF",
            name="Gulf Retail",
            country_code="KW",
            risk_region="standard",
            credit_limit_base=Decimal("80000.0000"),
            outstanding_base=Decimal("0.0000"),
            overdue_base=Decimal("0.0000"),
        )
        horizon = Customer(
            id=uuid.uuid4(),
            code="HORIZON",
            name="Horizon Trading",
            country_code="AE",
            risk_region="high",
            credit_limit_base=Decimal("5000.0000"),
            outstanding_base=Decimal("2000.0000"),
            overdue_base=Decimal("1200.0000"),
        )
        db.add_all([marmara, gulf, horizon])
        db.add_all(
            [
                FxRate(base_currency="USD", quote_currency="USD", rate=Decimal("1"), effective_at=JAN, source="seed"),
                FxRate(base_currency="USD", quote_currency="EUR", rate=Decimal("1.08"), effective_at=JAN, source="seed"),
                FxRate(base_currency="USD", quote_currency="EUR", rate=Decimal("1.10"), effective_at=JUN, source="seed"),
                FxRate(base_currency="USD", quote_currency="KWD", rate=Decimal("3.25"), effective_at=JAN, source="seed"),
                FxRate(base_currency="USD", quote_currency="TRY", rate=Decimal("0.029"), effective_at=JAN, source="seed"),
            ]
        )
        for rule in DEFAULT_RULES:
            db.add(RuleConfig(id=uuid.uuid4(), enabled=True, **rule))
        db.flush()

        def line(sku, qty, price, cost, discount="0", tax="0") -> LineInput:
            return LineInput(
                sku=sku,
                quantity=Decimal(qty),
                unit_price=Decimal(price),
                unit_cost=Decimal(cost),
                discount_percent=Decimal(discount),
                tax_percent=Decimal(tax),
            )

        evaluate_order(
            db,
            sales,
            customer_id=marmara.id,
            customer_code=None,
            currency=Currency.USD,
            as_of=AS_OF,
            client_reference="SO-1001",
            lines=[line("FABRIC-ROLL", "2", "40.00", "15.00")],
        )
        evaluate_order(
            db,
            sales,
            customer_id=gulf.id,
            customer_code=None,
            currency=Currency.KWD,
            as_of=AS_OF,
            client_reference="SO-1002",
            lines=[line("SPARE-KWD", "3", "10.125", "4.000")],
        )
        evaluate_order(
            db,
            sales,
            customer_id=marmara.id,
            customer_code=None,
            currency=Currency.USD,
            as_of=AS_OF,
            client_reference="SO-1003",
            lines=[line("SHOWROOM-SET", "1", "500.00", "200.00", discount="20")],
        )
        evaluate_order(
            db,
            sales,
            customer_id=horizon.id,
            customer_code=None,
            currency=Currency.EUR,
            as_of=AS_OF,
            client_reference="SO-1004",
            lines=[line("BULK-EUR", "1", "10000.00", "7000.00")],
        )
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed()
