"""Detach admin auth/RBAC, add refunds, Paj webhook events, and provider API trace logs.

Revision ID: o8a1b2c3d4e5
Revises: n7f8a0b1c2d3
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "o8a1b2c3d4e5"
down_revision: Union[str, Sequence[str], None] = ("n7f8a0b1c2d3", "x6d9e3f2a5b1")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    op.create_table(
        "admin_users",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=True),
        sa.Column("wallet_address", sa.String(length=64), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False, server_default=sa.text("'support'")),
        sa.Column("totp_secret_encrypted", sa.String(length=255), nullable=True),
        sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("must_complete_setup", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wallet_nonce", sa.String(length=128), nullable=True),
        sa.Column("wallet_nonce_expires_at", sa.DateTime(), nullable=True),
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True, if_not_exists=True)
    op.create_index("ix_admin_users_wallet_address", "admin_users", ["wallet_address"], unique=True, if_not_exists=True)
    op.create_index("ix_admin_users_role", "admin_users", ["role"], if_not_exists=True)
    op.create_index("ix_admin_users_is_active", "admin_users", ["is_active"], if_not_exists=True)

    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("admin_user_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=False),
        sa.Column("token_jti", sa.String(length=64), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=128), nullable=False),
        sa.Column("auth_method", sa.String(length=24), nullable=False, server_default=sa.text("'password'")),
        sa.Column("setup_only", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_admin_sessions_admin_user_id", "admin_sessions", ["admin_user_id"], if_not_exists=True)
    op.create_index("ix_admin_sessions_token_jti", "admin_sessions", ["token_jti"], unique=True, if_not_exists=True)
    op.create_index("ix_admin_sessions_refresh_token_hash", "admin_sessions", ["refresh_token_hash"], unique=True, if_not_exists=True)
    op.create_index("ix_admin_sessions_revoked_at", "admin_sessions", ["revoked_at"], if_not_exists=True)

    op.create_table(
        "admin_audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("admin_user_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=True),
        sa.Column("admin_email", sa.String(length=255), nullable=True),
        sa.Column("admin_role", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("before_json", sa.Text(), nullable=True),
        sa.Column("after_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'ok'")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_admin_audit_logs_admin_user_id", "admin_audit_logs", ["admin_user_id"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_action", "admin_audit_logs", ["action"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_resource_type", "admin_audit_logs", ["resource_type"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_resource_id", "admin_audit_logs", ["resource_id"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_request_id", "admin_audit_logs", ["request_id"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_status", "admin_audit_logs", ["status"], if_not_exists=True)
    op.create_index("ix_admin_audit_logs_created_at", "admin_audit_logs", ["created_at"], if_not_exists=True)

    op.create_table(
        "refunds",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("payment_intent_id", sa.Uuid(), sa.ForeignKey("payment_intents.id"), nullable=True),
        sa.Column("fiat_payment_id", sa.Uuid(), sa.ForeignKey("fiat_payments.id"), nullable=True),
        sa.Column("paj_order_id", sa.Uuid(), sa.ForeignKey("paj_offramp_orders.id"), nullable=True),
        sa.Column("payout_fiat_payment_id", sa.Uuid(), sa.ForeignKey("fiat_payments.id"), nullable=True),
        sa.Column("rail", sa.String(length=32), nullable=False),
        sa.Column("reason_code", sa.String(length=48), nullable=False),
        sa.Column("reason_note", sa.String(length=500), nullable=False),
        sa.Column("amount_ngn", sa.String(length=32), nullable=True),
        sa.Column("amount_atomic", sa.String(length=64), nullable=True),
        sa.Column("token_symbol", sa.String(length=16), nullable=True),
        sa.Column("destination_bank_code", sa.String(length=64), nullable=True),
        sa.Column("destination_bank_name", sa.String(length=199), nullable=True),
        sa.Column("destination_account_number", sa.String(length=64), nullable=True),
        sa.Column("destination_account_name", sa.String(length=199), nullable=True),
        sa.Column("destination_wallet_address", sa.String(length=64), nullable=True),
        sa.Column("tx_signature", sa.String(length=128), nullable=True),
        sa.Column("external_reference", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("requires_dual_approval", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'requested'")),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column("requested_by_admin_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=False),
        sa.Column("approved_by_admin_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=True),
        sa.Column("executed_by_admin_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=True),
        sa.Column("rejected_by_admin_id", sa.Uuid(), sa.ForeignKey("admin_users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    for col, unique in (
        ("payment_intent_id", False),
        ("fiat_payment_id", False),
        ("paj_order_id", False),
        ("payout_fiat_payment_id", False),
        ("rail", False),
        ("reason_code", False),
        ("idempotency_key", True),
        ("status", False),
        ("requested_by_admin_id", False),
        ("approved_by_admin_id", False),
        ("executed_by_admin_id", False),
        ("rejected_by_admin_id", False),
        ("created_at", False),
    ):
        op.create_index(f"ix_refunds_{col}", "refunds", [col], unique=unique, if_not_exists=True)

    op.create_table(
        "paj_webhook_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("paj_order_id", sa.String(length=128), nullable=True),
        sa.Column("local_order_id", sa.Uuid(), sa.ForeignKey("paj_offramp_orders.id"), nullable=True),
        sa.Column("status_reported", sa.String(length=32), nullable=True),
        sa.Column("tx_signature", sa.String(length=128), nullable=True),
        sa.Column("signature_valid", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("matched", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("header_timestamp", sa.String(length=32), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("error_reason", sa.String(length=255), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        if_not_exists=True,
    )
    for col in ("paj_order_id", "local_order_id", "status_reported", "signature_valid", "matched", "request_id", "received_at"):
        op.create_index(f"ix_paj_webhook_events_{col}", "paj_webhook_events", [col], if_not_exists=True)

    op.create_table(
        "provider_api_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("method", sa.String(length=12), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("payment_intent_id", sa.Uuid(), nullable=True),
        sa.Column("paj_order_id", sa.Uuid(), nullable=True),
        sa.Column("fiat_payment_id", sa.Uuid(), nullable=True),
        sa.Column("bank_account_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    for col in ("provider", "path", "http_status", "success", "request_id", "payment_intent_id", "paj_order_id", "fiat_payment_id", "bank_account_id", "created_at"):
        op.create_index(f"ix_provider_api_logs_{col}", "provider_api_logs", [col], if_not_exists=True)

    if is_pg:
        op.execute('ALTER TABLE "user" DROP COLUMN IF EXISTS is_admin')
        op.execute('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS email VARCHAR(255)')
        op.execute('CREATE UNIQUE INDEX IF NOT EXISTS ix_user_email ON "user" (email)')
        op.execute('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE')
        op.execute('ALTER TABLE "user" ADD COLUMN IF NOT EXISTS suspended_reason VARCHAR')
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS bank_account_id UUID")
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS refund_id UUID")
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS site_id UUID")
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS actor_type VARCHAR")
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS actor_id VARCHAR")
        op.execute("ALTER TABLE payment_trace_events ADD COLUMN IF NOT EXISTS request_id VARCHAR")
    else:
        with op.batch_alter_table("user") as batch_op:
            batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
            batch_op.add_column(sa.Column("is_suspended", sa.Boolean(), nullable=False, server_default=sa.false()))
            batch_op.add_column(sa.Column("suspended_reason", sa.String(), nullable=True))
        op.create_index("ix_user_email", "user", ["email"], unique=True, if_not_exists=True)
        with op.batch_alter_table("payment_trace_events") as batch_op:
            batch_op.add_column(sa.Column("bank_account_id", sa.Uuid(), nullable=True))
            batch_op.add_column(sa.Column("refund_id", sa.Uuid(), nullable=True))
            batch_op.add_column(sa.Column("site_id", sa.Uuid(), nullable=True))
            batch_op.add_column(sa.Column("actor_type", sa.String(), nullable=True))
            batch_op.add_column(sa.Column("actor_id", sa.String(), nullable=True))
            batch_op.add_column(sa.Column("request_id", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_table("provider_api_logs")
    op.drop_table("paj_webhook_events")
    op.drop_table("refunds")
    op.drop_table("admin_audit_logs")
    op.drop_table("admin_sessions")
    op.drop_table("admin_users")
