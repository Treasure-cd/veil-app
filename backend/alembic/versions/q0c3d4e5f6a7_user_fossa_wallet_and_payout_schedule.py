"""add user fossapay wallet procurement, payout mode/schedule, and intent settlement link

Revision ID: q0c3d4e5f6a7
Revises: p9b2c3d4e5f6
Create Date: 2026-12-07
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "q0c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "p9b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column("payout_mode", sa.String(length=16), nullable=False, server_default="immediate"),
    )
    op.add_column("user", sa.Column("payout_schedule", sa.String(length=16), nullable=True))
    op.add_column(
        "user",
        sa.Column("payout_min_ngn", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("user", sa.Column("last_scheduled_payout_at", sa.DateTime(), nullable=True))
    op.add_column(
        "user",
        sa.Column(
            "fossapay_setup_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_configured",
        ),
    )
    op.add_column("user", sa.Column("fossapay_customer_id", sa.String(length=64), nullable=True))
    op.add_column("user", sa.Column("fossapay_wallet_id", sa.String(length=64), nullable=True))
    op.add_column("user", sa.Column("fossapay_split_code", sa.String(length=32), nullable=True))
    op.add_column("user", sa.Column("fossapay_wallet_reference", sa.String(length=100), nullable=True))
    op.add_column("user", sa.Column("fossapay_bank_name", sa.String(length=120), nullable=True))
    op.add_column("user", sa.Column("fossapay_bank_code", sa.String(length=20), nullable=True))
    op.add_column("user", sa.Column("fossapay_account_number", sa.String(length=32), nullable=True))
    op.add_column("user", sa.Column("fossapay_consent_at", sa.DateTime(), nullable=True))
    op.create_index("ix_user_fossapay_customer_id", "user", ["fossapay_customer_id"], unique=True)
    op.create_index("ix_user_fossapay_wallet_id", "user", ["fossapay_wallet_id"], unique=True)
    op.create_index("ix_user_fossapay_split_code", "user", ["fossapay_split_code"], unique=True)

    op.add_column("fiat_payments", sa.Column("source_wallet_id", sa.String(length=64), nullable=True))
    op.add_column("payment_intents", sa.Column("settled_by_payout_id", sa.Uuid(), nullable=True))
    op.create_index(
        "ix_payment_intents_settled_by_payout_id",
        "payment_intents",
        ["settled_by_payout_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_payment_intents_settled_by_payout_id",
        "payment_intents",
        "fiat_payments",
        ["settled_by_payout_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_payment_intents_settled_by_payout_id", "payment_intents", type_="foreignkey")
    op.drop_index("ix_payment_intents_settled_by_payout_id", table_name="payment_intents")
    op.drop_column("payment_intents", "settled_by_payout_id")
    op.drop_column("fiat_payments", "source_wallet_id")

    op.drop_index("ix_user_fossapay_split_code", table_name="user")
    op.drop_index("ix_user_fossapay_wallet_id", table_name="user")
    op.drop_index("ix_user_fossapay_customer_id", table_name="user")
    for col in (
        "fossapay_consent_at",
        "fossapay_account_number",
        "fossapay_bank_code",
        "fossapay_bank_name",
        "fossapay_wallet_reference",
        "fossapay_split_code",
        "fossapay_wallet_id",
        "fossapay_customer_id",
        "fossapay_setup_status",
        "last_scheduled_payout_at",
        "payout_min_ngn",
        "payout_schedule",
        "payout_mode",
    ):
        op.drop_column("user", col)
