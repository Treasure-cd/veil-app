from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, String, Text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WhatsAppLink(SQLModel, table=True):
    __tablename__ = "whatsapp_links"

    id: int | None = Field(default=None, primary_key=True)
    merchant_id: UUID = Field(foreign_key="user.id", index=True)
    phone_e164: str = Field(sa_column=Column(String, unique=True, nullable=False, index=True))
    source: str = Field(default="code")
    linked_at: datetime = Field(default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WhatsAppSession(SQLModel, table=True):
    __tablename__ = "whatsapp_sessions"

    phone_e164: str = Field(primary_key=True)
    state: str
    draft_memo: str | None = Field(default=None)
    draft_amount_ngn: str | None = Field(default=None)
    draft_receive_mode: str | None = Field(default=None)
    draft_crypto_only: bool = Field(default=False)
    context_json: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    expires_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WhatsAppMessage(SQLModel, table=True):
    __tablename__ = "whatsapp_messages"

    message_sid: str = Field(primary_key=True)
    received_at: datetime = Field(default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    reply_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    reply_message_id: str | None = Field(default=None, max_length=128)
    processing_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    replied_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class WhatsAppOutboundMessage(SQLModel, table=True):
    """Provider delivery state for every outbound WhatsApp message."""

    __tablename__ = "whatsapp_outbound_messages"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    recipient_phone: str = Field(index=True)
    message_type: str = Field(default="text")
    idempotency_key: str = Field(unique=True, index=True)
    provider_message_id: str | None = Field(default=None, max_length=128, index=True)
    status: str = Field(default="queued", index=True)
    payload_json: str = Field(sa_column=Column(Text, nullable=False))
    error_json: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = Field(default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False))


class WhatsAppLinkCode(SQLModel, table=True):
    __tablename__ = "whatsapp_link_codes"

    code: str = Field(primary_key=True, max_length=6)
    merchant_id: UUID = Field(foreign_key="user.id", index=True)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    used_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class WhatsAppSetupToken(SQLModel, table=True):
    __tablename__ = "whatsapp_setup_tokens"

    token: str = Field(primary_key=True, max_length=64)
    phone_e164: str = Field(index=True)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    used_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class WhatsAppAuthChallenge(SQLModel, table=True):
    __tablename__ = "whatsapp_auth_challenges"

    token: str = Field(primary_key=True, max_length=64)
    code: str = Field(sa_column=Column(String(12), unique=True, nullable=False, index=True))
    phone_e164: str | None = Field(default=None, index=True)
    user_id: UUID | None = Field(default=None, foreign_key="user.id", index=True)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    verified_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))
    consumed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True), nullable=True))


class WhatsAppDecisionRecord(SQLModel, table=True):
    """Signed provenance for a payment link created from a WhatsApp message."""

    __tablename__ = "whatsapp_decision_records"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    payment_intent_id: UUID = Field(
        ..., foreign_key="payment_intents.id", unique=True, index=True
    )
    message_sha256: str = Field(..., max_length=64, index=True)
    message_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    parser_source: str = Field(..., max_length=32)
    parser_model: str | None = Field(default=None, max_length=120)
    parsed_json: str = Field(sa_column=Column(Text, nullable=False))
    rate_ngn_per_token: str | None = Field(default=None)
    signature: str = Field(..., max_length=128)
    signing_key_id: str = Field(..., max_length=64, index=True)
    canonical_json: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(
        default_factory=utc_now, sa_column=Column(DateTime(timezone=True), nullable=False)
    )
