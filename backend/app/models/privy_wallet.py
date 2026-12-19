from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PrivyExecWallet(SQLModel, table=True):
    """Optional Privy-managed Solana embedded wallet for non-wallet Site Execs."""

    __tablename__ = "privy_exec_wallets"

    id: UUID = Field(primary_key=True, default_factory=uuid4)
    user_id: UUID = Field(foreign_key="user.id", unique=True, index=True)
    privy_wallet_id: str = Field(unique=True, max_length=128)
    solana_address: str = Field(unique=True, index=True, max_length=64)
    created_at: datetime = Field(default_factory=utc_now_naive)
    updated_at: datetime = Field(default_factory=utc_now_naive)
