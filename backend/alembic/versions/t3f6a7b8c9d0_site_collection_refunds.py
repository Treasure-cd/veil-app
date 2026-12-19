"""add site-owner collection refund columns to refunds table

Revision ID: t3f6a7b8c9d0
Revises: s2e5f6a7b8c9
Create Date: 2026-12-19
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "t3f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "s2e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("refunds", "requested_by_admin_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("refunds", sa.Column("requested_by_user_id", sa.Uuid(), nullable=True))
    op.add_column("refunds", sa.Column("site_id", sa.Uuid(), nullable=True))
    op.add_column("refunds", sa.Column("collection_submission_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_refunds_requested_by_user_id",
        "refunds",
        "user",
        ["requested_by_user_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_refunds_site_id",
        "refunds",
        "sites",
        ["site_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_refunds_collection_submission_id",
        "refunds",
        "site_collection_submissions",
        ["collection_submission_id"],
        ["id"],
    )
    op.create_index("ix_refunds_requested_by_user_id", "refunds", ["requested_by_user_id"], unique=False)
    op.create_index("ix_refunds_site_id", "refunds", ["site_id"], unique=False)
    op.create_index(
        "ix_refunds_collection_submission_id",
        "refunds",
        ["collection_submission_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_refunds_collection_submission_id", table_name="refunds")
    op.drop_index("ix_refunds_site_id", table_name="refunds")
    op.drop_index("ix_refunds_requested_by_user_id", table_name="refunds")
    op.drop_constraint("fk_refunds_collection_submission_id", "refunds", type_="foreignkey")
    op.drop_constraint("fk_refunds_site_id", "refunds", type_="foreignkey")
    op.drop_constraint("fk_refunds_requested_by_user_id", "refunds", type_="foreignkey")
    op.drop_column("refunds", "collection_submission_id")
    op.drop_column("refunds", "site_id")
    op.drop_column("refunds", "requested_by_user_id")
    op.alter_column("refunds", "requested_by_admin_id", existing_type=sa.Uuid(), nullable=False)
