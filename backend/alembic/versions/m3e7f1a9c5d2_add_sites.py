"""add owner-managed public sites

Revision ID: m3e7f1a9c5d2
Revises: l7b9c1d3e5f6
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "m3e7f1a9c5d2"
down_revision: Union[str, Sequence[str], None] = "l7b9c1d3e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    page_data_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "sites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=48), nullable=False),
        sa.Column("slug_locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("draft_data", page_data_type, nullable=False),
        sa.Column("published_data", page_data_type, nullable=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_sites_owner_id", "sites", ["owner_id"], unique=False)
    op.create_index("ix_sites_status", "sites", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sites_status", table_name="sites")
    op.drop_index("ix_sites_owner_id", table_name="sites")
    op.drop_table("sites")
