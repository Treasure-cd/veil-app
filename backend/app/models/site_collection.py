from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, JSON, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models.site import utc_now


class SiteCategory(SQLModel, table=True):
    """Admin-defined category for grouping site collections (e.g. 100L, 200L, Alumni)."""

    __tablename__ = "site_categories"
    __table_args__ = (
        UniqueConstraint("site_id", "slug", name="uq_site_categories_site_slug"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    name: str = Field(max_length=60)
    slug: str = Field(max_length=64)
    description: str | None = Field(default=None, max_length=200)
    sort_order: int = Field(default=0)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SiteCollection(SQLModel, table=True):
    __tablename__ = "site_collections"
    __table_args__ = (
        UniqueConstraint("site_id", "slug", name="uq_site_collections_site_slug"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    category_id: UUID | None = Field(
        default=None, foreign_key="site_categories.id", index=True
    )
    name: str = Field(max_length=80)
    slug: str = Field(max_length=48)
    description: str | None = Field(default=None, max_length=500)
    amount_ngn: int = Field(ge=1)
    fee_bearer: str = Field(default="customer", max_length=16)
    historical_teller_enabled: bool = Field(default=False)
    visibility: str = Field(default="public", max_length=16, index=True)
    access_mode: str = Field(default="public", max_length=24, index=True)
    share_token: str | None = Field(
        default=None, max_length=64, unique=True, index=True
    )
    form_fields: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        ),
    )
    status: str = Field(default="draft", max_length=16, index=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    published_at: datetime | None = Field(default=None)


class SiteCollectionSubmission(SQLModel, table=True):
    __tablename__ = "site_collection_submissions"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    collection_id: UUID = Field(foreign_key="site_collections.id", index=True)
    payment_intent_id: UUID | None = Field(
        default=None,
        foreign_key="payment_intents.id",
        unique=True,
        index=True,
    )
    user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True)
    payer_name: str | None = Field(default=None, max_length=120)
    payer_email: str | None = Field(default=None, max_length=255, index=True)
    payer_phone_e164: str | None = Field(default=None, max_length=32, index=True)
    source: str = Field(default="web", max_length=24)
    fee_bearer: str | None = Field(default=None, max_length=16)
    response_data: dict[str, Any] = Field(
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        ),
    )
    created_at: datetime = Field(default_factory=utc_now)


class SiteMembership(SQLModel, table=True):
    """Per-site delegated administrator access without transferring ownership."""

    __tablename__ = "site_memberships"
    __table_args__ = (
        UniqueConstraint("site_id", "user_id", name="uq_site_memberships_site_user"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    user_id: UUID = Field(foreign_key="user.id", index=True)
    role: str = Field(default="site_admin", max_length=24, index=True)
    invited_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SiteReceiptTemplate(SQLModel, table=True):
    """Sanitized customizable HTML receipt template scoped to a site or collection."""

    __tablename__ = "site_receipt_templates"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    collection_id: UUID | None = Field(
        default=None, foreign_key="site_collections.id", index=True
    )
    name: str = Field(max_length=80)
    html_template: str = Field(sa_column=Column(Text, nullable=False))
    status: str = Field(default="draft", max_length=24, index=True)
    created_by_user_id: UUID = Field(foreign_key="user.id")
    approved_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    approved_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class HistoricalTellerSubmission(SQLModel, table=True):
    """Historical (pre-Site) bank teller upload routed strictly to human review."""

    __tablename__ = "historical_teller_submissions"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    collection_id: UUID = Field(foreign_key="site_collections.id", index=True)
    collection_submission_id: UUID | None = Field(
        default=None, foreign_key="site_collection_submissions.id", index=True
    )
    submitted_by_user_id: UUID | None = Field(
        default=None, foreign_key="user.id", index=True
    )
    parent_submission_id: UUID | None = Field(
        default=None, foreign_key="historical_teller_submissions.id", index=True
    )
    payer_name: str | None = Field(default=None, max_length=120)
    payer_email: str | None = Field(default=None, max_length=255, index=True)
    payer_phone_e164: str | None = Field(default=None, max_length=32, index=True)
    payer_reference: str | None = Field(default=None, max_length=120, index=True)
    claimed_amount_ngn: int | None = Field(default=None)
    claimed_paid_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    claimed_bank_name: str | None = Field(default=None, max_length=120)
    claimed_reference: str | None = Field(default=None, max_length=120, index=True)
    response_data: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        ),
    )
    status: str = Field(default="submitted", max_length=24, index=True)

    # Private Cloudinary asset metadata only — never expose a public URL.
    cloudinary_public_id: str | None = Field(default=None, max_length=255, index=True)
    cloudinary_resource_type: str | None = Field(default=None, max_length=32)
    cloudinary_delivery_type: str | None = Field(default=None, max_length=32)
    cloudinary_asset_id: str | None = Field(default=None, max_length=128)
    original_filename: str | None = Field(default=None, max_length=255)
    detected_mime_type: str = Field(max_length=64)
    file_size_bytes: int = Field(ge=1)
    file_sha256: str = Field(max_length=64, index=True)
    perceptual_hash: str | None = Field(default=None, max_length=64, index=True)

    duplicate_flags: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        ),
    )

    # Advisory OCR results kept strictly separate from evidence & reviewer decision.
    ocr_status: str = Field(default="pending", max_length=24, index=True)
    ocr_engine: str | None = Field(default=None, max_length=48)
    ocr_raw_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    ocr_extracted_json: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=True,
        ),
    )
    ocr_confidence: float | None = Field(default=None)
    ocr_error: str | None = Field(default=None, max_length=500)
    ocr_processed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )

    reviewer_corrected_fields: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=True,
        ),
    )
    reviewed_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    reviewed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    review_reason: str | None = Field(default=None, max_length=500)
    retention_eligible_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True, index=True)
    )
    asset_deleted_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SiteCollectionReceipt(SQLModel, table=True):
    """Idempotent issued receipt bound to a verified payment or approved teller."""

    __tablename__ = "site_collection_receipts"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    receipt_number: str = Field(max_length=48, unique=True, index=True)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    collection_id: UUID = Field(foreign_key="site_collections.id", index=True)
    template_id: UUID | None = Field(
        default=None, foreign_key="site_receipt_templates.id", index=True
    )
    source_type: str = Field(max_length=24, index=True)
    payment_intent_id: UUID | None = Field(
        default=None, foreign_key="payment_intents.id", unique=True, index=True
    )
    historical_submission_id: UUID | None = Field(
        default=None,
        foreign_key="historical_teller_submissions.id",
        unique=True,
        index=True,
    )
    status: str = Field(default="issued", max_length=24, index=True)
    payer_user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True)
    payer_name: str | None = Field(default=None, max_length=120)
    payer_reference: str | None = Field(default=None, max_length=120)
    payer_email: str | None = Field(default=None, max_length=255, index=True)
    payer_phone_e164: str | None = Field(default=None, max_length=32, index=True)
    amount_ngn: int = Field(ge=1)
    paid_at: datetime = Field(default_factory=utc_now)
    rendered_html: str = Field(sa_column=Column(Text, nullable=False))
    issued_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    issued_at: datetime = Field(default_factory=utc_now)
    revoked_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    revoked_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    revoked_reason: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SiteAuditEvent(SQLModel, table=True):
    """Immutable site-scoped audit trail for membership, fee, template, teller, and receipt events."""

    __tablename__ = "site_audit_events"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    collection_id: UUID | None = Field(
        default=None, foreign_key="site_collections.id", index=True
    )
    actor_type: str = Field(max_length=24, index=True)
    actor_id: str | None = Field(default=None, max_length=64, index=True)
    action: str = Field(max_length=64, index=True)
    target_type: str = Field(max_length=40)
    target_id: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=500)
    details: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=True,
        ),
    )
    created_at: datetime = Field(default_factory=utc_now, index=True)


class SiteSubscription(SQLModel, table=True):
    """Opt-in subscription to receive alerts when a Site publishes new collections."""

    __tablename__ = "site_subscriptions"
    __table_args__ = (
        UniqueConstraint("site_id", "user_id", name="uq_site_subscriptions_site_user"),
        UniqueConstraint("site_id", "phone_e164", name="uq_site_subscriptions_site_phone"),
        UniqueConstraint("site_id", "email", name="uq_site_subscriptions_site_email"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True)
    phone_e164: str | None = Field(default=None, max_length=32, index=True)
    email: str | None = Field(default=None, max_length=255, index=True)
    channel: str = Field(default="whatsapp", max_length=16)
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class SiteSubscriptionCategory(SQLModel, table=True):
    """Links a SiteSubscription to specific SiteCategory preferences (empty = all categories)."""

    __tablename__ = "site_subscription_categories"
    __table_args__ = (
        UniqueConstraint(
            "subscription_id",
            "category_id",
            name="uq_site_sub_categories_sub_cat",
        ),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    subscription_id: UUID = Field(foreign_key="site_subscriptions.id", index=True)
    category_id: UUID = Field(foreign_key="site_categories.id", index=True)
    created_at: datetime = Field(default_factory=utc_now)


class SiteCollectionInvite(SQLModel, table=True):
    """Direct invitation to a private collection (Google Docs-style sharing by phone/email/wallet/link)."""

    __tablename__ = "site_collection_invites"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    collection_id: UUID = Field(foreign_key="site_collections.id", index=True)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    invited_by_user_id: UUID | None = Field(default=None, foreign_key="user.id")
    invitee_user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True)
    invitee_name: str | None = Field(default=None, max_length=120)
    invitee_email: str | None = Field(default=None, max_length=255, index=True)
    invitee_phone_e164: str | None = Field(default=None, max_length=32, index=True)
    invitee_wallet: str | None = Field(default=None, max_length=64, index=True)
    invite_token: str = Field(max_length=64, unique=True, index=True)
    status: str = Field(default="invited", max_length=24, index=True)
    notified_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    paid_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=False), nullable=True)
    )
    submission_id: UUID | None = Field(
        default=None, foreign_key="site_collection_submissions.id", index=True
    )
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
