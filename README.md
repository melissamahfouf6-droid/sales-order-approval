# Multi-Currency Sales Order Approval and Risk Scoring

A sales order is priced in the currency the customer was quoted, converted to USD with the FX rate that was in force at `as_of`, scored against configurable rules, and placed on an approval queue. A manager cannot finish an order that finance has to see, and the audit log cannot be edited.

Base currency for this build is USD. Transaction currencies are USD, EUR, KWD, and TRY. KWD is stored to 3 decimal places. Amounts are `decimal` strings. JSON numbers are rejected so a float cannot change a fils or a cent.

## Architecture

```mermaid
flowchart TD
  sales[Sales token] --> evaluate["POST /orders/evaluate"]
  evaluate --> price[Price each line in the original currency]
  price --> fx[Lock the FX rate in force at as_of]
  fx --> rules[Run the enabled rules]
  rules --> route{Highest tier}
  route -->|none| approved[approved]
  route -->|manager or finance| manager[pending_manager]
  manager -->|manager approves a manager-tier order| approved
  manager -->|manager approves a finance-tier order| finance[pending_finance]
  manager -->|manager rejects| rejected[rejected]
  finance -->|finance approves| approved
  finance -->|finance rejects| rejected
  approved --> audit[(audit_events append-only)]
  rejected --> audit
  manager --> audit
  finance --> audit
```

Sales, manager, and finance are different tokens. There is no endpoint that sets `status` directly.

## Risk rules

Rules live in `rule_configs`. Evaluation reads the rows, so a threshold change does not need a code change. Hits are sorted by code. The score is the sum of the weights. The queue is the highest tier, not the score.

| Code | What trips it | Tier | Weight |
| --- | --- | --- | --- |
| `high_value` | Base grand total above 10,000.00 USD | finance | 30 |
| `unusual_discount` | A line discount above 15%, or above 40% | manager, then finance | 20, then 40 |
| `negative_margin` | Net unit price, after discount and currency rounding, is below unit cost | finance | 50 |
| `credit_utilization` | Outstanding + overdue + this order is above 80% of the limit, or above 100% | manager, then finance | 15, then 40 |
| `overdue_balance` | Overdue base balance is above 0 | finance | 25 |
| `cross_border` | Customer country is not TR | manager | 10 |
| `high_risk_region` | Customer `risk_region` is `high` | finance | 35 |

Score bands: 0 is low, 1–30 is medium, 31 and above is high. A finance rule still starts at `pending_manager`. The manager can only move it to `pending_finance`.

Rounding is half up onto the currency's minor unit. Tax is rounded on each line and then summed, so two lines of 8.5% on 1.00 USD become 0.09 + 0.09 = 0.18, not 0.17.

The FX rate is the latest row for that pair with `effective_at` at or before `as_of`. The original net, tax, and total are stored beside the base amounts and are not rewritten when someone approves the order. Sending the same `client_reference` again returns the stored order.

## Run it

Docker is the one-command path. It migrates, seeds, and serves the API on port 8077.

```bash
docker compose up --build
```

Interactive docs are at http://localhost:8077/docs.

Demo tokens, seeded on boot:

| Role | Token |
| --- | --- |
| sales | `sales-demo-token` |
| manager | `manager-demo-token` |
| finance | `finance-demo-token` |

Seeded customers: `MARMARA` (TR, standard), `GULF` (KW, standard), `HORIZON` (AE, high risk, overdue, tight limit). Seeded orders `SO-1001` through `SO-1004` show an auto-approval, a KWD cross-border order, a 20% discount, and a finance-tier EUR order. The database password in `docker-compose.yml` is the local demo password.

Without Docker, from a virtualenv with PostgreSQL running:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
createdb approval || true
export DATABASE_URL=postgresql+psycopg://approval:approval@localhost:5432/approval
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --host 0.0.0.0 --port 8077
```

Tests:

```bash
pytest
```

Integration tests expect `postgresql+psycopg://approval:approval@127.0.0.1:5432/approval_test`. Create that database once. They truncate it themselves.

## API

Evaluate a finance-tier order. March 2026 still uses the 1.08 EUR rate, not the 1.10 rate dated 1 June 2026, so 10,000.00 EUR becomes 10,800.00 USD.

```bash
curl -s -X POST http://localhost:8077/orders/evaluate \
  -H "Authorization: Bearer sales-demo-token" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_code": "HORIZON",
    "currency": "EUR",
    "as_of": "2026-03-15T09:00:00Z",
    "client_reference": "SO-2001",
    "lines": [
      {
        "sku": "BULK-EUR",
        "quantity": "1",
        "unit_price": "10000.00",
        "unit_cost": "7000.00",
        "discount_percent": "0",
        "tax_percent": "0"
      }
    ]
  }'
```

The response has `status: pending_manager`, `required_tier: finance`, and both `original` and `base` totals. Copy `id`, then:

```bash
curl -s -X POST http://localhost:8077/orders/ORDER_ID/approve \
  -H "Authorization: Bearer manager-demo-token" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Commercial terms accepted."}'
```

That call stops at `pending_finance`. A second manager approval is rejected. Finance finishes it:

```bash
curl -s -X POST http://localhost:8077/orders/ORDER_ID/approve \
  -H "Authorization: Bearer finance-demo-token" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Limit and overdue balance reviewed."}'
```

Reject instead with a reason of at least 3 characters:

```bash
curl -s -X POST http://localhost:8077/orders/ORDER_ID/reject \
  -H "Authorization: Bearer finance-demo-token" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Overdue balance is still open."}'
```

The audit trail:

```bash
curl -s http://localhost:8077/orders/ORDER_ID/audit \
  -H "Authorization: Bearer sales-demo-token"
```

Each row has the actor, the rule hits, the FX rate, and the status change. `UPDATE` and `DELETE` on `audit_events` raise `audit_events is immutable`.

A KWD line keeps fils. Three units at 10.125 KWD total 30.375 KWD, which is 98.72 USD at the seeded 3.25 rate:

```bash
curl -s -X POST http://localhost:8077/orders/evaluate \
  -H "Authorization: Bearer sales-demo-token" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_code": "GULF",
    "currency": "KWD",
    "as_of": "2026-03-15T09:00:00Z",
    "client_reference": "SO-2002",
    "lines": [
      {
        "sku": "SPARE-KWD",
        "quantity": "3",
        "unit_price": "10.125",
        "unit_cost": "4.000",
        "discount_percent": "0",
        "tax_percent": "0"
      }
    ]
  }'
```

`GULF` is in Kuwait, so this also raises `cross_border` and waits on a manager. A clean domestic order, `MARMARA` in TRY or USD under every threshold, is auto-approved and the audit contains `evaluated` and `auto_approved`.

## Layout

```
app/domain     currency rounding, line pricing, approval state machine
app/rules      the seven rules and their seed values
app/services   evaluate and decide, including the audit rows
app/api        routes and request checks
app/db         SQLAlchemy models and the session
alembic        schema, checks, and the audit trigger
scripts/seed.py
tests/unit
tests/integration
```
