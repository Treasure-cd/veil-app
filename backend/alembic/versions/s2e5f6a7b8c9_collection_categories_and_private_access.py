"""add site categories, category subscriptions, and private collection invites

Revision ID: s2e5f6a7b8c9
Revises: r1d4e5f6a7b8
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "s2e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "r1d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "site_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("site_id", "slug", name="uq_site_categories_site_slug"),
    )
    op.create_index("ix_site_categories_site_id", "site_categories", ["site_id"], unique=False)

    op.add_column(
        "site_collections",
        sa.Column("category_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "site_collections",
        sa.Column("visibility", sa.String(length=16), nullable=False, server_default="public"),
    )
    op.add_column(
        "site_collections",
        sa.Column("access_mode", sa.String(length=24), nullable=False, server_default="public"),
    )
    op.add_column(
        "site_collections",
        sa.Column("share_token", sa.String(length=64), nullable=True),
    )
    op.create_foreign_key(
        "fk_site_collections_category_id",
        "site_collections",
        "site_categories",
        ["category_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_site_collections_category_id", "site_collections", ["category_id"], unique=False)
    op.create_index("ix_site_collections_visibility", "site_collections", ["visibility"], unique=False)
    op.create_index("ix_site_collections_access_mode", "site_collections", ["access_mode"], unique=False)
    op.create_index("ix_site_collections_share_token", "site_collections", ["share_token"], unique=True)

    op.create_table(
        "site_subscription_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["subscription_id"], ["site_subscriptions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["site_categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "subscription_id",
            "category_id",
            name="uq_site_sub_categories_sub_cat",
        ),
    )
    op.create_index(
        "ix_site_subscription_categories_subscription_id",
        "site_subscription_categories",
        ["subscription_id"],
        unique=False,
    )
    op.create_index(
        "ix_site_subscription_categories_category_id",
        "site_subscription_categories",
        ["category_id"],
        unique=False,
    )

    op.create_table(
        "site_collection_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("invited_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("invitee_user_id", sa.Uuid(), nullable=True),
        sa.Column("invitee_name", sa.String(length=120), nullable=True),
        sa.Column("invitee_email", sa.String(length=255), nullable=True),
        sa.Column("invitee_phone_e164", sa.String(length=32), nullable=True),
        sa.Column("invitee_wallet", sa.String(length=64), nullable=True),
        sa.Column("invite_token", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="invited"),
        sa.Column("notified_at", sa.DateTime(), nullable=True),
        sa.Column("paid_at", sa.DateTime(), nullable=True),
        sa.Column("submission_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["collection_id"], ["site_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["invitee_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["submission_id"], ["site_collection_submissions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_site_collection_invites_collection_id", "site_collection_invites", ["collection_id"], unique=False)
    op.create_index("ix_site_collection_invites_site_id", "site_collection_invites", ["site_id"], unique=False)
    op.create_index("ix_site_collection_invites_invitee_user_id", "site_collection_invites", ["invitee_user_id"], unique=False)
    op.create_index("ix_site_collection_invites_invitee_email", "site_collection_invites", ["invitee_email"], unique=False)
    op.create_index("ix_site_collection_invites_invitee_phone_e164", "site_collection_invites", ["invitee_phone_e164"], unique=False)
    op.create_index("ix_site_collection_invites_invitee_wallet", "site_collection_invites", ["invitee_wallet"], unique=False)
    op.create_index("ix_site_collection_invites_invite_token", "site_collection_invites", ["invite_token"], unique=True)
    op.create_index("ix_site_collection_invites_status", "site_collection_invites", ["status"], unique=False)
    op.create_index("ix_site_collection_invites_submission_id", "site_collection_invites", ["submission_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_site_collection_invites_submission_id", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_status", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_invite_token", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_invitee_wallet", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_invitee_phone_e164", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_invitee_email", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_invitee_user_id", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_site_id", table_name="site_collection_invites")
    op.drop_index("ix_site_collection_invites_collection_id", table_name="site_collection_invites")
    op.drop_table("site_collection_invites")

    op.drop_index("ix_site_subscription_categories_category_id", table_name="site_subscription_categories")
    op.drop_index("ix_site_subscription_categories_subscription_id", table_name="site_subscription_categories")
    op.drop_table("site_subscription_categories")

    op.drop_index("ix_site_collections_share_token", table_name="site_collections")
    op.drop_index("ix_site_collections_access_mode", table_name="site_collections")
    op.drop_index("ix_site_collections_visibility", table_name="site_collections")
    op.drop_index("ix_site_collections_category_id", table_name="site_collections")
    op.drop_constraint("fk_site_collections_category_id", "site_collections", type_="foreignkey")
    op.drop_column("site_collections", "share_token")
    op.drop_column("site_collections", "access_mode")
    op.drop_column("site_collections", "visibility")
    op.drop_column("site_collections", "category_id")

    op.drop_index("ix_site_categories_site_id", table_name="site_categories")
    op.drop_table("site_categories")
