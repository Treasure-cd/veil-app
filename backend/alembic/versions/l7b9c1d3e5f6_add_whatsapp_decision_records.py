"""add signed WhatsApp payment-link decision records

Revision ID: l7b9c1d3e5f6
Revises: k6a8b0c2d4e6
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "l7b9c1d3e5f6"
down_revision: Union[str, Sequence[str], None] = "k6a8b0c2d4e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_decision_records",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "payment_intent_id",
            sa.Uuid(),
            sa.ForeignKey("payment_intents.id"),
            nullable=False,
        ),
        sa.Column("message_sha256", sa.String(length=64), nullable=False),
        sa.Column("message_text", sa.Text(), nullable=True),
        sa.Column("parser_source", sa.String(length=32), nullable=False),
        sa.Column("parser_model", sa.String(length=120), nullable=True),
        sa.Column("parsed_json", sa.Text(), nullable=False),
        sa.Column("rate_ngn_per_token", sa.String(), nullable=True),
        sa.Column("signature", sa.String(length=128), nullable=False),
        sa.Column("signing_key_id", sa.String(length=64), nullable=False),
        sa.Column("canonical_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        if_not_exists=True,
    )
    op.create_index(
        "ix_whatsapp_decision_records_payment_intent_id",
        "whatsapp_decision_records",
        ["payment_intent_id"],
        unique=True,
        if_not_exists=True,
    )
    op.create_index(
        "ix_whatsapp_decision_records_message_sha256",
        "whatsapp_decision_records",
        ["message_sha256"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_whatsapp_decision_records_signing_key_id",
        "whatsapp_decision_records",
        ["signing_key_id"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_whatsapp_decision_records_signing_key_id",
        table_name="whatsapp_decision_records",
    )
    op.drop_index(
        "ix_whatsapp_decision_records_message_sha256",
        table_name="whatsapp_decision_records",
    )
    op.drop_index(
        "ix_whatsapp_decision_records_payment_intent_id",
        table_name="whatsapp_decision_records",
    )
    op.drop_table("whatsapp_decision_records")
