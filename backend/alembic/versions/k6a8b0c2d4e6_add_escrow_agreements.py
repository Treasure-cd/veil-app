"""add opt-in escrow agreements and activity

Revision ID: k6a8b0c2d4e6
Revises: j5f7a9b1c3d4
Create Date: 2026-11-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "k6a8b0c2d4e6"
down_revision: Union[str, Sequence[str], None] = "j5f7a9b1c3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "escrow_agreements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("depositor", sa.String(length=64), nullable=False),
        sa.Column("escrow_id", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("token", sa.String(length=8), nullable=False),
        sa.Column("mint", sa.String(length=64), nullable=False),
        sa.Column("total_amount_atomic", sa.String(), nullable=False),
        sa.Column("release_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recipients_json", sa.Text(), nullable=False),
        sa.Column("agreement_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("on_chain_state", sa.String(), nullable=True),
        sa.Column("escrow_address", sa.String(), nullable=True),
        sa.Column("vault_address", sa.String(), nullable=True),
        sa.Column(
            "released_amount_atomic", sa.String(), nullable=False, server_default="0"
        ),
        sa.Column(
            "released_bitmap", sa.String(), nullable=False, server_default="0"
        ),
        sa.Column("init_signature", sa.String(), nullable=True),
        sa.Column("fund_signature", sa.String(), nullable=True),
        sa.Column("lock_signature", sa.String(), nullable=True),
        sa.Column("release_signature", sa.String(), nullable=True),
        sa.Column("release_signatures_json", sa.Text(), nullable=True),
        sa.Column("cancel_signature", sa.String(), nullable=True),
        sa.Column("refund_signature", sa.String(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "escrow_id", name="uq_escrow_agreements_user_escrow_id"
        ),
    )
    for column in (
        "user_id",
        "status",
        "on_chain_state",
        "escrow_address",
    ):
        op.create_index(
            f"ix_escrow_agreements_{column}",
            "escrow_agreements",
            [column],
            unique=False,
        )

    op.create_table(
        "escrow_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agreement_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("signature", sa.String(), nullable=True),
        sa.Column("details_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agreement_id"], ["escrow_agreements.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("agreement_id", "event_type", "signature"):
        op.create_index(
            f"ix_escrow_events_{column}",
            "escrow_events",
            [column],
            unique=False,
        )


def downgrade() -> None:
    op.drop_table("escrow_events")
    op.drop_table("escrow_agreements")
