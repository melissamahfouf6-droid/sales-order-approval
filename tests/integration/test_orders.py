from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

AS_OF = "2026-03-15T09:00:00Z"


def evaluate(client, world, **overrides):
    body = {
        "customer_id": str(world["customer"].id),
        "currency": "USD",
        "as_of": AS_OF,
        "client_reference": "SO-1",
        "lines": [
            {
                "sku": "SKU",
                "quantity": "1",
                "unit_price": "100.00",
                "unit_cost": "40.00",
                "discount_percent": "0",
                "tax_percent": "0",
            }
        ],
    }
    body.update(overrides)
    return client.post("/orders/evaluate", json=body, headers={"Authorization": "Bearer sales-demo-token"})


def test_auto_approval_keeps_original_currency_and_writes_two_audit_rows(client, world):
    response = evaluate(client, world)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["required_tier"] == "none"
    assert body["risk_score"] == 0
    assert body["original"]["total"] == "100.0000" or Decimal(body["original"]["total"]) == Decimal("100.00")
    assert body["currency"] == "USD"
    assert body["replayed"] is False
    audit = client.get(f"/orders/{body['id']}/audit", headers={"Authorization": "Bearer sales-demo-token"})
    assert [row["event_type"] for row in audit.json()] == ["evaluated", "auto_approved"]


def test_kwd_amounts_survive_and_eur_uses_the_rate_in_force(client, world):
    kwd = evaluate(
        client,
        world,
        currency="KWD",
        client_reference="SO-KWD",
        lines=[{"sku": "FILS", "quantity": "3", "unit_price": "10.125", "unit_cost": "4.000", "discount_percent": "0", "tax_percent": "0"}],
    )
    assert kwd.status_code == 200, kwd.text
    assert Decimal(kwd.json()["original"]["total"]) == Decimal("30.375")
    assert Decimal(kwd.json()["base"]["total"]) == Decimal("98.72")
    assert kwd.json()["currency"] == "KWD"
    assert Decimal(kwd.json()["lines"][0]["unit_price"]) == Decimal("10.125")

    march = evaluate(
        client,
        world,
        currency="EUR",
        client_reference="SO-EUR-MARCH",
        lines=[{"sku": "EUR", "quantity": "1", "unit_price": "100.00", "unit_cost": "40.00", "discount_percent": "0", "tax_percent": "0"}],
    )
    july = evaluate(
        client,
        world,
        currency="EUR",
        as_of="2026-07-01T00:00:00Z",
        client_reference="SO-EUR-JULY",
        lines=[{"sku": "EUR", "quantity": "1", "unit_price": "100.00", "unit_cost": "40.00", "discount_percent": "0", "tax_percent": "0"}],
    )
    assert Decimal(march.json()["original"]["total"]) == Decimal("100.00")
    assert Decimal(july.json()["original"]["total"]) == Decimal("100.00")
    assert Decimal(march.json()["fx_rate"]) == Decimal("1.08")
    assert Decimal(july.json()["fx_rate"]) == Decimal("1.10")
    assert Decimal(march.json()["base"]["total"]) == Decimal("108.00")
    assert Decimal(july.json()["base"]["total"]) == Decimal("110.00")


def test_replay_does_not_overwrite_the_original_amount(client, world):
    first = evaluate(client, world, client_reference="SO-REPLAY")
    second = evaluate(
        client,
        world,
        client_reference="SO-REPLAY",
        lines=[{"sku": "OTHER", "quantity": "9", "unit_price": "999.99", "unit_cost": "1", "discount_percent": "0", "tax_percent": "0"}],
    )
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert second.json()["id"] == first.json()["id"]
    assert Decimal(second.json()["original"]["total"]) == Decimal(first.json()["original"]["total"])
    assert second.json()["lines"][0]["sku"] == "SKU"


def test_sales_cannot_approve_and_manager_cannot_skip_finance(client, world):
    created = evaluate(
        client,
        world,
        client_reference="SO-FINANCE",
        lines=[{"sku": "BULK", "quantity": "1", "unit_price": "12000.00", "unit_cost": "8000.00", "discount_percent": "0", "tax_percent": "0"}],
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["status"] == "pending_manager"
    assert body["required_tier"] == "finance"
    order_id = body["id"]
    sales = client.post(f"/orders/{order_id}/approve", json={}, headers={"Authorization": "Bearer sales-demo-token"})
    assert sales.status_code == 403
    assert sales.json()["error"]["code"] == "forbidden"
    finance_too_soon = client.post(
        f"/orders/{order_id}/approve", json={}, headers={"Authorization": "Bearer finance-demo-token"}
    )
    assert finance_too_soon.status_code == 403
    stepped = client.post(f"/orders/{order_id}/approve", json={}, headers={"Authorization": "Bearer manager-demo-token"})
    assert stepped.status_code == 200, stepped.text
    assert stepped.json()["status"] == "pending_finance"
    assert Decimal(stepped.json()["original"]["total"]) == Decimal("12000.00")
    skipped = client.post(f"/orders/{order_id}/approve", json={}, headers={"Authorization": "Bearer manager-demo-token"})
    assert skipped.status_code == 403
    done = client.post(
        f"/orders/{order_id}/approve",
        json={"reason": "Limit reviewed."},
        headers={"Authorization": "Bearer finance-demo-token"},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "approved"
    audit = client.get(f"/orders/{order_id}/audit", headers={"Authorization": "Bearer manager-demo-token"}).json()
    assert [row["event_type"] for row in audit] == ["evaluated", "escalated", "approved"]
    assert audit[0]["payload"]["rules"][0]["code"] == "high_value"


def test_discount_stops_at_the_manager_and_rejection_needs_a_reason(client, world):
    created = evaluate(
        client,
        world,
        client_reference="SO-DISC",
        lines=[{"sku": "SET", "quantity": "1", "unit_price": "500.00", "unit_cost": "200.00", "discount_percent": "20", "tax_percent": "0"}],
    )
    assert created.json()["required_tier"] == "manager"
    order_id = created.json()["id"]
    missing = client.post(f"/orders/{order_id}/reject", json={"reason": "no"}, headers={"Authorization": "Bearer manager-demo-token"})
    assert missing.status_code == 422
    rejected = client.post(
        f"/orders/{order_id}/reject",
        json={"reason": "Discount is not on the price list."},
        headers={"Authorization": "Bearer manager-demo-token"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    again = client.post(f"/orders/{order_id}/approve", json={}, headers={"Authorization": "Bearer manager-demo-token"})
    assert again.status_code == 409


def test_json_numbers_and_missing_rates_are_rejected(client, world):
    floated = evaluate(
        client,
        world,
        client_reference="SO-FLOAT",
        lines=[{"sku": "X", "quantity": 1, "unit_price": 10.1, "unit_cost": "1", "discount_percent": "0", "tax_percent": "0"}],
    )
    assert floated.status_code == 422
    missing = client.post("/orders/evaluate", json={"customer_id": str(world["customer"].id), "currency": "TRY", "as_of": AS_OF, "client_reference": "SO-TRY", "lines": [{"sku": "T", "quantity": "1", "unit_price": "10", "unit_cost": "1", "discount_percent": "0", "tax_percent": "0"}]}, headers={"Authorization": "Bearer sales-demo-token"})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "missing_fx_rate"
    anonymous = client.post("/orders/evaluate", json={})
    assert anonymous.status_code == 401


def test_audit_rows_cannot_be_updated_or_deleted(client, world, db):
    created = evaluate(client, world, client_reference="SO-AUDIT")
    assert created.status_code == 200
    with pytest.raises(DBAPIError, match="immutable"):
        db.execute(text("UPDATE audit_events SET reason = 'tampered'"))
        db.commit()
    db.rollback()
    with pytest.raises(DBAPIError, match="immutable"):
        db.execute(text("DELETE FROM audit_events"))
        db.commit()
    db.rollback()
