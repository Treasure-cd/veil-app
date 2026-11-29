from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EscrowAgreement(SQLModel, table=True):
    """Off-chain mirror of an on-chain Veil escrow agreement.

    The Solana program is the source of truth for custody and payouts. This row
    stores the human-readable agreement, the exact on-chain commitments, and the
    signatures the user submitted so the UI can resume at any point.
    """

    __tablename__ = "escrow_agreements"
    __table_args__ = (
        UniqueConstraint("user_id", "escrow_id", name="uq_escrow_agreements_user_escrow_id"),
    )

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    user_id: UUID = Field(..., foreign_key="user.id", index=True)
    depositor: str = Field(..., max_length=64)
    escrow_id: str = Field(..., max_length=20)
    title: str = Field(..., max_length=160)
    token: str = Field(..., max_length=8)
    mint: str = Field(..., max_length=64)
    total_amount_atomic: str = Field(...)
    release_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    recipients_json: str = Field(...)
    agreement_hash: Optional[str] = Field(default=None, max_length=64)

    status: str = Field(default="draft", index=True)
    on_chain_state: Optional[str] = Field(default=None, index=True)
    escrow_address: Optional[str] = Field(default=None, index=True)
    vault_address: Optional[str] = Field(default=None)
    released_amount_atomic: str = Field(default="0")
    released_bitmap: str = Field(default="0")

    init_signature: Optional[str] = Field(default=None)
    fund_signature: Optional[str] = Field(default=None)
    lock_signature: Optional[str] = Field(default=None)
    release_signature: Optional[str] = Field(default=None)
    release_signatures_json: Optional[str] = Field(default=None)
    cancel_signature: Optional[str] = Field(default=None)
    refund_signature: Optional[str] = Field(default=None)

    last_synced_at: Optional[datetime] = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    failure_reason: Optional[str] = Field(default=None)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class EscrowEvent(SQLModel, table=True):
    """Append-only escrow activity log for signatures and reconciliation."""

    __tablename__ = "escrow_events"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    agreement_id: UUID = Field(
        ..., foreign_key="escrow_agreements.id", index=True
    )
    event_type: str = Field(..., index=True)
    signature: Optional[str] = Field(default=None, index=True)
    details_json: Optional[str] = Field(default=None)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
