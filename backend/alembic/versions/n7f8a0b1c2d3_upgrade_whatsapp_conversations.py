"""Add structured WhatsApp conversation and outbound delivery state."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "n7f8a0b1c2d3"
down_revision: Union[str, Sequence[str], None] = "v4c8d2f6a1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("whatsapp_sessions", sa.Column("draft_amount_ngn", sa.String(), nullable=True))
    op.add_column("whatsapp_sessions", sa.Column("draft_receive_mode", sa.String(), nullable=True))
    op.add_column("whatsapp_sessions", sa.Column("draft_crypto_only", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("whatsapp_sessions", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("whatsapp_messages", sa.Column("reply_message_id", sa.String(length=128), nullable=True))
    op.add_column("whatsapp_messages", sa.Column("processing_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "whatsapp_outbound_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recipient_phone", sa.String(), nullable=False),
        sa.Column("message_type", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("error_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_whatsapp_outbound_messages_recipient_phone", "whatsapp_outbound_messages", ["recipient_phone"])
    op.create_index("ix_whatsapp_outbound_messages_provider_message_id", "whatsapp_outbound_messages", ["provider_message_id"])
    op.create_index("ix_whatsapp_outbound_messages_status", "whatsapp_outbound_messages", ["status"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_outbound_messages_status", table_name="whatsapp_outbound_messages")
    op.drop_index("ix_whatsapp_outbound_messages_provider_message_id", table_name="whatsapp_outbound_messages")
    op.drop_index("ix_whatsapp_outbound_messages_recipient_phone", table_name="whatsapp_outbound_messages")
    op.drop_table("whatsapp_outbound_messages")
    op.drop_column("whatsapp_messages", "processing_at")
    op.drop_column("whatsapp_messages", "reply_message_id")
    op.drop_column("whatsapp_sessions", "expires_at")
    op.drop_column("whatsapp_sessions", "draft_crypto_only")
    op.drop_column("whatsapp_sessions", "draft_receive_mode")
    op.drop_column("whatsapp_sessions", "draft_amount_ngn")
