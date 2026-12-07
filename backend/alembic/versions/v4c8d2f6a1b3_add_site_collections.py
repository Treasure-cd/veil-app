"""add site payment collections and form submissions

Revision ID: v4c8d2f6a1b3
Revises: m3e7f1a9c5d2
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "v4c8d2f6a1b3"
down_revision: Union[str, Sequence[str], None] = "m3e7f1a9c5d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "site_collections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=48), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("amount_ngn", sa.Integer(), nullable=False),
        sa.Column("form_fields", json_type, nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("site_id", "slug", name="uq_site_collections_site_slug"),
    )
    op.add_column(
        "payment_intents",
        sa.Column("site_collection_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_payment_intents_site_collection_id",
        "payment_intents",
        ["site_collection_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_payment_intents_site_collection_id_site_collections",
        "payment_intents",
        "site_collections",
        ["site_collection_id"],
        ["id"],
    )
    op.create_index(
        "ix_site_collections_site_id", "site_collections", ["site_id"], unique=False
    )
    op.create_index(
        "ix_site_collections_status", "site_collections", ["status"], unique=False
    )
    op.create_table(
        "site_collection_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column("payment_intent_id", sa.Uuid(), nullable=True),
        sa.Column("response_data", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["collection_id"], ["site_collections.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["payment_intent_id"], ["payment_intents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_site_collection_submissions_collection_id",
        "site_collection_submissions",
        ["collection_id"],
        unique=False,
    )
    op.create_index(
        "ix_site_collection_submissions_payment_intent_id",
        "site_collection_submissions",
        ["payment_intent_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_site_collection_submissions_payment_intent_id",
        table_name="site_collection_submissions",
    )
    op.drop_index(
        "ix_site_collection_submissions_collection_id",
        table_name="site_collection_submissions",
    )
    op.drop_table("site_collection_submissions")
    op.drop_index("ix_site_collections_status", table_name="site_collections")
    op.drop_index("ix_site_collections_site_id", table_name="site_collections")
    op.drop_constraint(
        "fk_payment_intents_site_collection_id_site_collections",
        "payment_intents",
        type_="foreignkey",
    )
    op.drop_index("ix_payment_intents_site_collection_id", table_name="payment_intents")
    op.drop_column("payment_intents", "site_collection_id")
    op.drop_table("site_collections")
