import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

os.environ["DATABASE_URL"] = "postgresql+psycopg://approval:approval@127.0.0.1:5432/approval_test"
os.environ["BASE_CURRENCY"] = "USD"

from app.config import get_settings  # noqa: E402
from app.db.models import Customer, FxRate, RuleConfig, User  # noqa: E402
from app.db import session as db_session  # noqa: E402
from app.main import app  # noqa: E402
from app.rules.defaults import DEFAULT_RULES  # noqa: E402

get_settings.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def migrated():
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def db():
    engine = db_session.get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE audit_events, order_lines, orders, fx_rates, rule_configs, customers, users "
                "RESTART IDENTITY CASCADE"
            )
        )
    assert db_session.SessionLocal is not None
    session = db_session.SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def world(db):
    sales = User(id=uuid.uuid4(), email="sales@example.com", full_name="Selin Kaya", role="sales", token="sales-demo-token")
    manager = User(id=uuid.uuid4(), email="manager@example.com", full_name="Emre Demir", role="manager", token="manager-demo-token")
    finance = User(id=uuid.uuid4(), email="finance@example.com", full_name="Amina El-Sayed", role="finance", token="finance-demo-token")
    db.add_all([sales, manager, finance])
    marmara = Customer(
        id=uuid.uuid4(),
        code="MARMARA",
        name="Marmara Textiles",
        country_code="TR",
        risk_region="standard",
        credit_limit_base=Decimal("50000"),
        outstanding_base=Decimal("0"),
        overdue_base=Decimal("0"),
    )
    db.add(marmara)
    january = datetime(2026, 1, 1, tzinfo=timezone.utc)
    june = datetime(2026, 6, 1, tzinfo=timezone.utc)
    db.add_all(
        [
            FxRate(base_currency="USD", quote_currency="USD", rate=Decimal("1"), effective_at=january, source="test"),
            FxRate(base_currency="USD", quote_currency="EUR", rate=Decimal("1.08"), effective_at=january, source="test"),
            FxRate(base_currency="USD", quote_currency="EUR", rate=Decimal("1.10"), effective_at=june, source="test"),
            FxRate(base_currency="USD", quote_currency="KWD", rate=Decimal("3.25"), effective_at=january, source="test"),
        ]
    )
    for rule in DEFAULT_RULES:
        db.add(RuleConfig(id=uuid.uuid4(), enabled=True, **rule))
    db.commit()
    return {"sales": sales, "manager": manager, "finance": finance, "customer": marmara, "db": db}


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
