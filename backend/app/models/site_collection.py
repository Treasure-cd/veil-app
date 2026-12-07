from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SiteCollection(SQLModel, table=True):
    __tablename__ = "site_collections"
    __table_args__ = (
        UniqueConstraint("site_id", "slug", name="uq_site_collections_site_slug"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    site_id: UUID = Field(foreign_key="sites.id", index=True)
    name: str = Field(max_length=80)
    slug: str = Field(max_length=48)
    description: Optional[str] = Field(default=None, max_length=500)
    amount_ngn: int = Field(gt=0)
    form_fields: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    )
    status: str = Field(default="draft", max_length=16, index=True)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    published_at: Optional[datetime] = Field(default=None)


class SiteCollectionSubmission(SQLModel, table=True):
    __tablename__ = "site_collection_submissions"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    collection_id: UUID = Field(
        sa_column=Column(ForeignKey("site_collections.id", ondelete="CASCADE"), nullable=False, index=True)
    )
    payment_intent_id: Optional[UUID] = Field(
        default=None, foreign_key="payment_intents.id", unique=True
    )
    response_data: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    )
    created_at: datetime = Field(default_factory=utc_now)
