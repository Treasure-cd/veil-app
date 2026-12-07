"""Add site memberships, collection fee/historical flags, tellers, receipts, and WhatsApp wizard context.

Revision ID: p9b2c3d4e5f6
Revises: o8a1b2c3d4e5
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "p9b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "o8a1b2c3d4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    with op.batch_alter_table("site_collections") as batch_op:
        batch_op.add_column(
            sa.Column(
                "fee_bearer",
                sa.String(length=16),
                nullable=False,
                server_default="customer",
            )
        )
        batch_op.add_column(
            sa.Column(
                "historical_teller_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )

    with op.batch_alter_table("site_collection_submissions") as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("payer_name", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("payer_email", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("payer_phone_e164", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column(
                "source",
                sa.String(length=24),
                nullable=False,
                server_default="web",
            )
        )
        batch_op.add_column(sa.Column("fee_bearer", sa.String(length=16), nullable=True))
        batch_op.create_index(
            "ix_site_collection_submissions_user_id", ["user_id"], unique=False
        )
        batch_op.create_index(
            "ix_site_collection_submissions_payer_email", ["payer_email"], unique=False
        )
        batch_op.create_index(
            "ix_site_collection_submissions_payer_phone_e164",
            ["payer_phone_e164"],
            unique=False,
        )
        batch_op.create_foreign_key(
            "fk_site_collection_submissions_user_id_user",
            "user",
            ["user_id"],
            ["id"],
        )

    with op.batch_alter_table("whatsapp_sessions") as batch_op:
        batch_op.add_column(sa.Column("context_json", sa.Text(), nullable=True))

    op.create_table(
        "site_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False, server_default="site_admin"),
        sa.Column("invited_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("site_id", "user_id", name="uq_site_memberships_site_user"),
    )
    op.create_index("ix_site_memberships_site_id", "site_memberships", ["site_id"], unique=False)
    op.create_index("ix_site_memberships_user_id", "site_memberships", ["user_id"], unique=False)
    op.create_index("ix_site_memberships_role", "site_memberships", ["role"], unique=False)

    op.create_table(
        "site_receipt_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("html_template", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_id"], ["site_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_site_receipt_templates_site_id", "site_receipt_templates", ["site_id"], unique=False)
    op.create_index("ix_site_receipt_templates_collection_id", "site_receipt_templates", ["collection_id"], unique=False)
    op.create_index("ix_site_receipt_templates_status", "site_receipt_templates", ["status"], unique=False)

    op.create_table(
        "historical_teller_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column("collection_submission_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("parent_submission_id", sa.Uuid(), nullable=True),
        sa.Column("payer_name", sa.String(length=120), nullable=True),
        sa.Column("payer_email", sa.String(length=255), nullable=True),
        sa.Column("payer_phone_e164", sa.String(length=32), nullable=True),
        sa.Column("payer_reference", sa.String(length=120), nullable=True),
        sa.Column("claimed_amount_ngn", sa.Integer(), nullable=True),
        sa.Column("claimed_paid_at", sa.DateTime(), nullable=True),
        sa.Column("claimed_bank_name", sa.String(length=120), nullable=True),
        sa.Column("claimed_reference", sa.String(length=120), nullable=True),
        sa.Column("response_data", json_type, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="submitted"),
        sa.Column("cloudinary_public_id", sa.String(length=255), nullable=True),
        sa.Column("cloudinary_resource_type", sa.String(length=32), nullable=True),
        sa.Column("cloudinary_delivery_type", sa.String(length=32), nullable=True),
        sa.Column("cloudinary_asset_id", sa.String(length=128), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("detected_mime_type", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("perceptual_hash", sa.String(length=64), nullable=True),
        sa.Column("duplicate_flags", json_type, nullable=False),
        sa.Column("ocr_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("ocr_engine", sa.String(length=48), nullable=True),
        sa.Column("ocr_raw_text", sa.Text(), nullable=True),
        sa.Column("ocr_extracted_json", json_type, nullable=True),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.Column("ocr_error", sa.String(length=500), nullable=True),
        sa.Column("ocr_processed_at", sa.DateTime(), nullable=True),
        sa.Column("reviewer_corrected_fields", json_type, nullable=True),
        sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_reason", sa.String(length=500), nullable=True),
        sa.Column("retention_eligible_at", sa.DateTime(), nullable=True),
        sa.Column("asset_deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_id"], ["site_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_submission_id"], ["site_collection_submissions.id"]),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["parent_submission_id"], ["historical_teller_submissions.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in (
        "site_id",
        "collection_id",
        "collection_submission_id",
        "submitted_by_user_id",
        "parent_submission_id",
        "payer_email",
        "payer_phone_e164",
        "payer_reference",
        "claimed_reference",
        "status",
        "cloudinary_public_id",
        "file_sha256",
        "perceptual_hash",
        "ocr_status",
        "retention_eligible_at",
    ):
        op.create_index(f"ix_historical_teller_submissions_{col}", "historical_teller_submissions", [col], unique=False)

    op.create_table(
        "site_collection_receipts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("receipt_number", sa.String(length=48), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("payment_intent_id", sa.Uuid(), nullable=True),
        sa.Column("historical_submission_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="issued"),
        sa.Column("payer_user_id", sa.Uuid(), nullable=True),
        sa.Column("payer_name", sa.String(length=120), nullable=True),
        sa.Column("payer_reference", sa.String(length=120), nullable=True),
        sa.Column("payer_email", sa.String(length=255), nullable=True),
        sa.Column("payer_phone_e164", sa.String(length=32), nullable=True),
        sa.Column("amount_ngn", sa.Integer(), nullable=False),
        sa.Column("paid_at", sa.DateTime(), nullable=False),
        sa.Column("rendered_html", sa.Text(), nullable=False),
        sa.Column("issued_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("issued_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_id"], ["site_collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["template_id"], ["site_receipt_templates.id"]),
        sa.ForeignKeyConstraint(["payment_intent_id"], ["payment_intents.id"]),
        sa.ForeignKeyConstraint(["historical_submission_id"], ["historical_teller_submissions.id"]),
        sa.ForeignKeyConstraint(["payer_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["issued_by_user_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_site_collection_receipts_receipt_number", "site_collection_receipts", ["receipt_number"], unique=True)
    op.create_index("ix_site_collection_receipts_payment_intent_id", "site_collection_receipts", ["payment_intent_id"], unique=True)
    op.create_index("ix_site_collection_receipts_historical_submission_id", "site_collection_receipts", ["historical_submission_id"], unique=True)
    for col in (
        "site_id",
        "collection_id",
        "template_id",
        "source_type",
        "status",
        "payer_user_id",
        "payer_email",
        "payer_phone_e164",
    ):
        op.create_index(f"ix_site_collection_receipts_{col}", "site_collection_receipts", [col], unique=False)

    op.create_table(
        "site_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("collection_id", sa.Uuid(), nullable=True),
        sa.Column("actor_type", sa.String(length=24), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("details", json_type, nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["collection_id"], ["site_collections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("site_id", "collection_id", "actor_type", "actor_id", "action", "created_at"):
        op.create_index(f"ix_site_audit_events_{col}", "site_audit_events", [col], unique=False)


def downgrade() -> None:
    op.drop_table("site_audit_events")
    op.drop_table("site_collection_receipts")
    op.drop_table("historical_teller_submissions")
    op.drop_table("site_receipt_templates")
    op.drop_table("site_memberships")

    with op.batch_alter_table("whatsapp_sessions") as batch_op:
        batch_op.drop_column("context_json")

    with op.batch_alter_table("site_collection_submissions") as batch_op:
        batch_op.drop_constraint("fk_site_collection_submissions_user_id_user", type_="foreignkey")
        batch_op.drop_index("ix_site_collection_submissions_payer_phone_e164")
        batch_op.drop_index("ix_site_collection_submissions_payer_email")
        batch_op.drop_index("ix_site_collection_submissions_user_id")
        batch_op.drop_column("fee_bearer")
        batch_op.drop_column("source")
        batch_op.drop_column("payer_phone_e164")
        batch_op.drop_column("payer_email")
        batch_op.drop_column("payer_name")
        batch_op.drop_column("user_id")

    with op.batch_alter_table("site_collections") as batch_op:
        batch_op.drop_column("historical_teller_enabled")
        batch_op.drop_column("fee_bearer")
