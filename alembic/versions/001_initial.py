"""Initial schema and the append-only audit trigger.

Revision ID: 001_initial
Revises:
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("token", sa.String(255), nullable=False, unique=True),
        sa.CheckConstraint("role in ('sales', 'manager', 'finance')", name="ck_users_role"),
    )
    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("risk_region", sa.String(16), nullable=False),
        sa.Column("credit_limit_base", sa.Numeric(19, 4), nullable=False),
        sa.Column("outstanding_base", sa.Numeric(19, 4), nullable=False),
        sa.Column("overdue_base", sa.Numeric(19, 4), nullable=False),
        sa.CheckConstraint("risk_region in ('standard', 'high')", name="ck_customers_region"),
    )
    op.create_table(
        "fx_rates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("base_currency", sa.String(3), nullable=False),
        sa.Column("quote_currency", sa.String(3), nullable=False),
        sa.Column("rate", sa.Numeric(24, 12), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.UniqueConstraint("base_currency", "quote_currency", "effective_at", name="uq_fx_rate_slot"),
        sa.CheckConstraint("rate > 0", name="ck_fx_rate_positive"),
    )
    op.create_table(
        "rule_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("tier", sa.String(16), nullable=False),
        sa.Column("weight", sa.Integer, nullable=False),
        sa.Column("parameters", postgresql.JSONB, nullable=False),
    )
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("client_reference", sa.String(64), nullable=False, unique=True),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("base_currency", sa.String(3), nullable=False),
        sa.Column("fx_rate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("fx_rates.id"), nullable=False),
        sa.Column("fx_rate", sa.Numeric(24, 12), nullable=False),
        sa.Column("fx_effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("required_tier", sa.String(16), nullable=False),
        sa.Column("risk_score", sa.Integer, nullable=False),
        sa.Column("risk_band", sa.String(16), nullable=False),
        sa.Column("original_net", sa.Numeric(19, 4), nullable=False),
        sa.Column("original_tax", sa.Numeric(19, 4), nullable=False),
        sa.Column("original_total", sa.Numeric(19, 4), nullable=False),
        sa.Column("base_net", sa.Numeric(19, 4), nullable=False),
        sa.Column("base_tax", sa.Numeric(19, 4), nullable=False),
        sa.Column("base_total", sa.Numeric(19, 4), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("currency in ('USD', 'EUR', 'KWD', 'TRY')", name="ck_orders_currency"),
        sa.CheckConstraint(
            "status in ('draft', 'pending_manager', 'pending_finance', 'approved', 'rejected')",
            name="ck_orders_status",
        ),
    )
    op.create_table(
        "order_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("quantity", sa.Numeric(19, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(19, 4), nullable=False),
        sa.Column("unit_cost", sa.Numeric(19, 4), nullable=False),
        sa.Column("discount_percent", sa.Numeric(8, 4), nullable=False),
        sa.Column("tax_percent", sa.Numeric(8, 4), nullable=False),
        sa.Column("net", sa.Numeric(19, 4), nullable=False),
        sa.Column("tax", sa.Numeric(19, 4), nullable=False),
        sa.Column("total", sa.Numeric(19, 4), nullable=False),
        sa.Column("net_base", sa.Numeric(19, 4), nullable=False),
        sa.Column("tax_base", sa.Numeric(19, 4), nullable=False),
        sa.Column("total_base", sa.Numeric(19, 4), nullable=False),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=True),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
          RAISE EXCEPTION 'audit_events is immutable';
        END;
        $$;

        CREATE TRIGGER audit_events_no_update
        BEFORE UPDATE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();

        CREATE TRIGGER audit_events_no_delete
        BEFORE DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_delete ON audit_events")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_update ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_mutation()")
    op.drop_table("audit_events")
    op.drop_table("order_lines")
    op.drop_table("orders")
    op.drop_table("rule_configs")
    op.drop_table("fx_rates")
    op.drop_table("customers")
    op.drop_table("users")
