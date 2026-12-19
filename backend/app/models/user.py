from sqlmodel import SQLModel, Field
from uuid import uuid4, UUID
from datetime import datetime, timezone
from typing import Optional


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(SQLModel, table=True):
    id: UUID = Field(
        primary_key=True,
        default_factory=uuid4
    )

    address: str = Field(
        unique=True,
        index=True
    )

    email: Optional[str] = Field(
        default=None,
        unique=True,
        index=True,
        max_length=255,
    )

    nonce: Optional[str] = Field(default=None)

    nonce_expires_at: Optional[datetime] = Field(
        default=None
    )

    default_settlement_target: Optional[str] = Field(default=None)

    notification_channel: str = Field(default="whatsapp", max_length=16)

    payout_mode: str = Field(default="immediate", max_length=16)

    payout_schedule: Optional[str] = Field(default=None, max_length=16)

    payout_min_ngn: int = Field(default=0)

    last_scheduled_payout_at: Optional[datetime] = Field(default=None)

    fossapay_setup_status: str = Field(default="not_configured", max_length=32)

    fossapay_customer_id: Optional[str] = Field(default=None, unique=True, max_length=64)

    fossapay_wallet_id: Optional[str] = Field(default=None, unique=True, max_length=64)

    fossapay_split_code: Optional[str] = Field(default=None, unique=True, max_length=32)

    fossapay_wallet_reference: Optional[str] = Field(default=None, max_length=100)

    fossapay_bank_name: Optional[str] = Field(default=None, max_length=120)

    fossapay_bank_code: Optional[str] = Field(default=None, max_length=20)

    fossapay_account_number: Optional[str] = Field(default=None, max_length=32)

    fossapay_consent_at: Optional[datetime] = Field(default=None)

    is_suspended: bool = Field(default=False)

    suspended_reason: Optional[str] = Field(default=None)

    created_at: datetime = Field(
        default_factory=utc_now
    )

    updated_at: datetime = Field(
        default_factory=utc_now
    )
