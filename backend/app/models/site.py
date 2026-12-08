from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Site(SQLModel, table=True):
    __tablename__ = "sites"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    owner_id: UUID = Field(foreign_key="user.id", index=True)
    name: str = Field(max_length=80)
    slug: str = Field(max_length=48, unique=True)
    logo_url: str | None = Field(default=None, max_length=2048)
    slug_locked: bool = Field(default=False)
    status: str = Field(default="draft", max_length=16, index=True)
    draft_data: dict[str, Any] = Field(
        default_factory=lambda: {
            "root": {"props": {}},
            "content": [],
        },
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        ),
    )
    published_data: dict[str, Any] | None = Field(
        default=None,
        sa_column=Column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=True,
        ),
    )
    schema_version: int = Field(default=1)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    published_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=False), nullable=True),
    )
    fossapay_setup_status: str = Field(default="not_configured", max_length=32)
    fossapay_customer_id: str | None = Field(
        default=None, max_length=64, unique=True, index=True
    )
    fossapay_wallet_id: str | None = Field(
        default=None, max_length=64, unique=True, index=True
    )
    fossapay_split_code: str | None = Field(
        default=None, max_length=32, unique=True, index=True
    )
    fossapay_wallet_reference: str | None = Field(default=None, max_length=100)
    fossapay_bank_name: str | None = Field(default=None, max_length=120)
    fossapay_bank_code: str | None = Field(default=None, max_length=20)
    fossapay_account_number: str | None = Field(default=None, max_length=32)
    fossapay_consent_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=False), nullable=True),
    )
