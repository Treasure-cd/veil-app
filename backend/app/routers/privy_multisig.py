from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.privy_wallet import PrivyExecWallet
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.privy_wallets import (
    PrivyWalletClient,
    PrivyWalletError,
    broadcast_signed_solana_tx,
    is_privy_multisig_enabled,
    validate_multisig_transaction,
)
from core.config import settings
from core.session import get_session

router = APIRouter(prefix="/multisig/privy", tags=["Privy Embedded Multisig"])


class PrivySignAndSendRequest(BaseModel):
    transactionBase64: str = Field(min_length=32, max_length=8192)


def _serialize_wallet(record: PrivyExecWallet) -> dict[str, str]:
    return {
        "id": str(record.id),
        "privyWalletId": record.privy_wallet_id,
        "address": record.solana_address,
        "provider": "privy",
    }


def _require_enabled() -> str:
    if not is_privy_multisig_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Privy embedded exec wallets are not enabled on this server.",
        )
    return (settings.VEIL_TREASURY_PROGRAM_ID or "").strip()


@router.get("/status")
async def get_privy_multisig_status():
    enabled = is_privy_multisig_enabled()
    return {
        "enabled": enabled,
        "treasuryProgramId": (settings.VEIL_TREASURY_PROGRAM_ID or "").strip() if enabled else None,
        "network": settings.SOLANA_NETWORK,
    }


@router.get("/wallet")
async def get_my_privy_exec_wallet(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_enabled()
    stmt = select(PrivyExecWallet).where(PrivyExecWallet.user_id == user.id)
    existing = (await db.execute(stmt)).scalars().first()
    return {"wallet": _serialize_wallet(existing) if existing else None}


@router.post("/wallet")
async def provision_my_privy_exec_wallet(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_enabled()
    stmt = select(PrivyExecWallet).where(PrivyExecWallet.user_id == user.id)
    existing = (await db.execute(stmt)).scalars().first()
    if existing:
        return {"wallet": _serialize_wallet(existing), "created": False}

    client = PrivyWalletClient()
    try:
        provisioned = await client.create_solana_wallet()
    except PrivyWalletError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    record = PrivyExecWallet(
        user_id=user.id,
        privy_wallet_id=provisioned.wallet_id,
        solana_address=provisioned.address,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return {"wallet": _serialize_wallet(record), "created": True}


@router.post("/sign-and-send")
async def sign_and_send_privy_multisig_tx(
    req: PrivySignAndSendRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    treasury_program_id = _require_enabled()
    stmt = select(PrivyExecWallet).where(PrivyExecWallet.user_id == user.id)
    wallet = (await db.execute(stmt)).scalars().first()
    if not wallet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Activate your Privy embedded exec wallet before signing.",
        )

    client = PrivyWalletClient()
    try:
        validate_multisig_transaction(
            req.transactionBase64,
            expected_signer_address=wallet.solana_address,
            treasury_program_id=treasury_program_id,
        )
        signed_b64 = await client.sign_solana_transaction(
            wallet.privy_wallet_id,
            req.transactionBase64,
        )
        signature = await broadcast_signed_solana_tx(signed_b64)
    except PrivyWalletError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return {
        "signature": signature,
        "signerAddress": wallet.solana_address,
        "provider": "privy",
    }
