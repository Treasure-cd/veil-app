"""add per-site FossaPay customer wallet and routing state

Revision ID: x6d9e3f2a5b1
Revises: v4c8d2f6a1b3
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "x6d9e3f2a5b1"
down_revision: Union[str, Sequence[str], None] = "v4c8d2f6a1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "sites",
        sa.Column(
            "fossapay_setup_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_configured",
        ),
    )
    op.add_column("sites", sa.Column("fossapay_customer_id", sa.String(length=64)))
    op.add_column("sites", sa.Column("fossapay_wallet_id", sa.String(length=64)))
    op.add_column("sites", sa.Column("fossapay_split_code", sa.String(length=32)))
    op.add_column(
        "sites", sa.Column("fossapay_wallet_reference", sa.String(length=100))
    )
    op.add_column("sites", sa.Column("fossapay_bank_name", sa.String(length=120)))
    op.add_column("sites", sa.Column("fossapay_bank_code", sa.String(length=20)))
    op.add_column(
        "sites", sa.Column("fossapay_account_number", sa.String(length=32))
    )
    op.add_column("sites", sa.Column("fossapay_consent_at", sa.DateTime()))
    op.create_index(
        "ix_sites_fossapay_customer_id",
        "sites",
        ["fossapay_customer_id"],
        unique=True,
    )
    op.create_index(
        "ix_sites_fossapay_wallet_id",
        "sites",
        ["fossapay_wallet_id"],
        unique=True,
    )
    op.create_index(
        "ix_sites_fossapay_split_code",
        "sites",
        ["fossapay_split_code"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_sites_fossapay_split_code", table_name="sites")
    op.drop_index("ix_sites_fossapay_wallet_id", table_name="sites")
    op.drop_index("ix_sites_fossapay_customer_id", table_name="sites")
    op.drop_column("sites", "fossapay_consent_at")
    op.drop_column("sites", "fossapay_account_number")
    op.drop_column("sites", "fossapay_bank_code")
    op.drop_column("sites", "fossapay_bank_name")
    op.drop_column("sites", "fossapay_wallet_reference")
    op.drop_column("sites", "fossapay_split_code")
    op.drop_column("sites", "fossapay_wallet_id")
    op.drop_column("sites", "fossapay_customer_id")
    op.drop_column("sites", "fossapay_setup_status")
