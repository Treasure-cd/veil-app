"""add user notification preference, site subscriptions, and admin broadcasts

Revision ID: r1d4e5f6a7b8
Revises: q0c3d4e5f6a7
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "r1d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "q0c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column(
            "notification_channel",
            sa.String(length=16),
            nullable=False,
            server_default="whatsapp",
        ),
    )

    op.create_table(
        "site_subscriptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("phone_e164", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("channel", sa.String(length=16), nullable=False, server_default="whatsapp"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("site_id", "user_id", name="uq_site_subscriptions_site_user"),
        sa.UniqueConstraint("site_id", "phone_e164", name="uq_site_subscriptions_site_phone"),
        sa.UniqueConstraint("site_id", "email", name="uq_site_subscriptions_site_email"),
    )
    op.create_index("ix_site_subscriptions_site_id", "site_subscriptions", ["site_id"], unique=False)
    op.create_index("ix_site_subscriptions_user_id", "site_subscriptions", ["user_id"], unique=False)
    op.create_index("ix_site_subscriptions_phone_e164", "site_subscriptions", ["phone_e164"], unique=False)
    op.create_index("ix_site_subscriptions_email", "site_subscriptions", ["email"], unique=False)
    op.create_index("ix_site_subscriptions_is_active", "site_subscriptions", ["is_active"], unique=False)

    op.create_table(
        "admin_broadcasts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("admin_user_id", sa.Uuid(), nullable=False),
        sa.Column("admin_email", sa.String(length=255), nullable=True),
        sa.Column("audience_type", sa.String(length=32), nullable=False),
        sa.Column("channel_mode", sa.String(length=24), nullable=False, server_default="user_preference"),
        sa.Column("subject", sa.String(length=160), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("target_user_ids_json", sa.Text(), nullable=True),
        sa.Column("target_site_id", sa.Uuid(), nullable=True),
        sa.Column("total_recipients", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("whatsapp_sent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("email_sent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="sent"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["admin_user_id"], ["admin_users.id"]),
        sa.ForeignKeyConstraint(["target_site_id"], ["sites.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_broadcasts_admin_user_id", "admin_broadcasts", ["admin_user_id"], unique=False)
    op.create_index("ix_admin_broadcasts_audience_type", "admin_broadcasts", ["audience_type"], unique=False)
    op.create_index("ix_admin_broadcasts_target_site_id", "admin_broadcasts", ["target_site_id"], unique=False)
    op.create_index("ix_admin_broadcasts_status", "admin_broadcasts", ["status"], unique=False)
    op.create_index("ix_admin_broadcasts_created_at", "admin_broadcasts", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_admin_broadcasts_created_at", table_name="admin_broadcasts")
    op.drop_index("ix_admin_broadcasts_status", table_name="admin_broadcasts")
    op.drop_index("ix_admin_broadcasts_target_site_id", table_name="admin_broadcasts")
    op.drop_index("ix_admin_broadcasts_audience_type", table_name="admin_broadcasts")
    op.drop_index("ix_admin_broadcasts_admin_user_id", table_name="admin_broadcasts")
    op.drop_table("admin_broadcasts")

    op.drop_index("ix_site_subscriptions_is_active", table_name="site_subscriptions")
    op.drop_index("ix_site_subscriptions_email", table_name="site_subscriptions")
    op.drop_index("ix_site_subscriptions_phone_e164", table_name="site_subscriptions")
    op.drop_index("ix_site_subscriptions_user_id", table_name="site_subscriptions")
    op.drop_index("ix_site_subscriptions_site_id", table_name="site_subscriptions")
    op.drop_table("site_subscriptions")

    op.drop_column("user", "notification_channel")
