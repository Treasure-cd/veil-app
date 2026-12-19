from datetime import datetime, timezone
from enum import StrEnum
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, Text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now_aware() -> datetime:
    return datetime.now(timezone.utc)


class AdminRole(StrEnum):
    READONLY = "readonly"
    SUPPORT = "support"
    OPS_ADMIN = "ops_admin"
    SUPER_ADMIN = "super_admin"


class RefundRail(StrEnum):
    FOSSAPAY_PAYOUT = "fossapay_payout"
    ONCHAIN_VERIFIED = "onchain_verified"
    EXTERNAL_MANUAL = "external_manual"


class RefundStatus(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class RefundReasonCode(StrEnum):
    DUPLICATE_RAIL_PAYMENT = "duplicate_rail_payment"
    EXPIRED_LATE_PAYMENT = "expired_late_payment"
    OVERPAYMENT = "overpayment"
    FAILED_SETTLEMENT = "failed_settlement"
    MERCHANT_DISPUTE = "merchant_dispute"
    OTHER = "other"


class AdminUser(SQLModel, table=True):
    """Detached admin operator identity (independent from merchant User accounts)."""

    __tablename__ = "admin_users"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    email: Optional[str] = Field(default=None, unique=True, index=True, max_length=255)
    full_name: Optional[str] = Field(default=None, max_length=120)
    wallet_address: Optional[str] = Field(default=None, unique=True, index=True, max_length=64)
    password_hash: Optional[str] = Field(default=None, max_length=255)
    role: str = Field(default=AdminRole.SUPPORT.value, index=True, max_length=32)

    totp_secret_encrypted: Optional[str] = Field(default=None, max_length=255)
    totp_enabled: bool = Field(default=False)
    is_active: bool = Field(default=True, index=True)
    must_complete_setup: bool = Field(default=False)

    wallet_nonce: Optional[str] = Field(default=None, max_length=128)
    wallet_nonce_expires_at: Optional[datetime] = Field(default=None)

    failed_login_attempts: int = Field(default=0)
    locked_until: Optional[datetime] = Field(default=None)
    last_login_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AdminSession(SQLModel, table=True):
    """Server-side tracked admin JWT sessions enabling immediate revocation and MFA/setup gating."""

    __tablename__ = "admin_sessions"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    admin_user_id: UUID = Field(foreign_key="admin_users.id", index=True)
    token_jti: str = Field(unique=True, index=True, max_length=64)
    refresh_token_hash: str = Field(unique=True, index=True, max_length=128)
    auth_method: str = Field(default="password", max_length=24)  # "password" | "wallet"
    setup_only: bool = Field(default=False)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    user_agent: Optional[str] = Field(default=None, max_length=512)
    expires_at: datetime = Field(...)
    revoked_at: Optional[datetime] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class AdminAuditLog(SQLModel, table=True):
    """Immutable audit log of every admin login, mutation, refund, and config change."""

    __tablename__ = "admin_audit_logs"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    admin_user_id: Optional[UUID] = Field(default=None, foreign_key="admin_users.id", index=True)
    admin_email: Optional[str] = Field(default=None, max_length=255)
    admin_role: Optional[str] = Field(default=None, max_length=32)
    action: str = Field(index=True, max_length=80)
    resource_type: str = Field(index=True, max_length=64)
    resource_id: Optional[str] = Field(default=None, index=True, max_length=128)
    reason: Optional[str] = Field(default=None, max_length=500)
    request_id: Optional[str] = Field(default=None, index=True, max_length=64)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    before_json: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    after_json: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    status: str = Field(default="ok", index=True, max_length=24)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class Refund(SQLModel, table=True):
    """Tracks admin-initiated customer refunds with dual-control approval and idempotency."""

    __tablename__ = "refunds"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    payment_intent_id: Optional[UUID] = Field(
        default=None, foreign_key="payment_intents.id", index=True
    )
    fiat_payment_id: Optional[UUID] = Field(
        default=None, foreign_key="fiat_payments.id", index=True
    )
    paj_order_id: Optional[UUID] = Field(
        default=None, foreign_key="paj_offramp_orders.id", index=True
    )
    payout_fiat_payment_id: Optional[UUID] = Field(
        default=None, foreign_key="fiat_payments.id", index=True
    )

    rail: str = Field(index=True, max_length=32)
    reason_code: str = Field(index=True, max_length=48)
    reason_note: str = Field(max_length=500)

    amount_ngn: Optional[str] = Field(default=None, max_length=32)
    amount_atomic: Optional[str] = Field(default=None, max_length=64)
    token_symbol: Optional[str] = Field(default=None, max_length=16)

    destination_bank_code: Optional[str] = Field(default=None, max_length=64)
    destination_bank_name: Optional[str] = Field(default=None, max_length=199)
    destination_account_number: Optional[str] = Field(default=None, max_length=64)
    destination_account_name: Optional[str] = Field(default=None, max_length=199)
    destination_wallet_address: Optional[str] = Field(default=None, max_length=64)

    tx_signature: Optional[str] = Field(default=None, max_length=128)
    external_reference: Optional[str] = Field(default=None, max_length=128)
    idempotency_key: str = Field(unique=True, index=True, max_length=255)

    requires_dual_approval: bool = Field(default=False)
    status: str = Field(default=RefundStatus.REQUESTED.value, index=True, max_length=24)
    failure_reason: Optional[str] = Field(default=None, max_length=500)

    requested_by_admin_id: Optional[UUID] = Field(
        default=None, foreign_key="admin_users.id", index=True
    )
    requested_by_user_id: Optional[UUID] = Field(
        default=None, foreign_key="user.id", index=True
    )
    site_id: Optional[UUID] = Field(
        default=None, foreign_key="sites.id", index=True
    )
    collection_submission_id: Optional[UUID] = Field(
        default=None, foreign_key="site_collection_submissions.id", index=True
    )
    approved_by_admin_id: Optional[UUID] = Field(
        default=None, foreign_key="admin_users.id", index=True
    )
    executed_by_admin_id: Optional[UUID] = Field(
        default=None, foreign_key="admin_users.id", index=True
    )
    rejected_by_admin_id: Optional[UUID] = Field(
        default=None, foreign_key="admin_users.id", index=True
    )

    approved_at: Optional[datetime] = Field(default=None)
    executed_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    rejected_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now, index=True)
    updated_at: datetime = Field(default_factory=utc_now)


class PajWebhookEvent(SQLModel, table=True):
    """Audit and deduplication log for all incoming Paj Cash ramp webhook callbacks."""

    __tablename__ = "paj_webhook_events"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    paj_order_id: Optional[str] = Field(default=None, index=True, max_length=128)
    local_order_id: Optional[UUID] = Field(
        default=None, foreign_key="paj_offramp_orders.id", index=True
    )
    status_reported: Optional[str] = Field(default=None, index=True, max_length=32)
    tx_signature: Optional[str] = Field(default=None, max_length=128)
    signature_valid: bool = Field(default=False, index=True)
    matched: bool = Field(default=False, index=True)
    header_timestamp: Optional[str] = Field(default=None, max_length=32)
    payload_json: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    error_reason: Optional[str] = Field(default=None, max_length=255)
    request_id: Optional[str] = Field(default=None, index=True, max_length=64)
    received_at: datetime = Field(
        default_factory=utc_now_aware,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )


class ProviderApiLog(SQLModel, table=True):
    """Outbound HTTP call trace log for Paj Cash and FossaPay integrations."""

    __tablename__ = "provider_api_logs"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    provider: str = Field(index=True, max_length=32)  # "pajcash" | "fossapay"
    method: str = Field(max_length=12)
    path: str = Field(index=True, max_length=255)
    http_status: Optional[int] = Field(default=None, index=True)
    latency_ms: int = Field(default=0)
    success: bool = Field(default=True, index=True)
    error_message: Optional[str] = Field(default=None, max_length=500)
    request_id: Optional[str] = Field(default=None, index=True, max_length=64)
    payment_intent_id: Optional[UUID] = Field(default=None, index=True)
    paj_order_id: Optional[UUID] = Field(default=None, index=True)
    fiat_payment_id: Optional[UUID] = Field(default=None, index=True)
    bank_account_id: Optional[UUID] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class AdminBroadcast(SQLModel, table=True):
    """Audit and delivery summary for platform admin custom message blasts."""

    __tablename__ = "admin_broadcasts"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    admin_user_id: UUID = Field(foreign_key="admin_users.id", index=True)
    admin_email: Optional[str] = Field(default=None, max_length=255)
    audience_type: str = Field(index=True, max_length=32)  # "all" | "selected" | "single" | "site_subscribers"
    channel_mode: str = Field(default="user_preference", max_length=24)  # "user_preference" | "whatsapp" | "email" | "both"
    subject: Optional[str] = Field(default=None, max_length=160)
    body: str = Field(sa_column=Column(Text, nullable=False))
    target_user_ids_json: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    target_site_id: Optional[UUID] = Field(default=None, foreign_key="sites.id", index=True)
    total_recipients: int = Field(default=0)
    whatsapp_sent: int = Field(default=0)
    email_sent: int = Field(default=0)
    failed_count: int = Field(default=0)
    status: str = Field(default="sent", index=True, max_length=24)
    created_at: datetime = Field(default_factory=utc_now, index=True)
