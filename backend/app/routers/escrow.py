import json
import secrets
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from solders.pubkey import Pubkey

from app.models.escrow import EscrowAgreement, EscrowEvent, utc_now
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services import solana_escrow
from core.config import settings
from core.session import get_session

router = APIRouter(prefix="/escrow", tags=["escrow"])

U64_MAX = 2**64 - 1
MAX_RECIPIENTS = solana_escrow.MAX_RECIPIENTS


class EscrowRecipientRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    walletAddress: str
    amountAtomic: str


class CreateEscrowAgreementRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    token: str = "USDC"
    mint: Optional[str] = None
    releaseAt: str
    recipients: List[EscrowRecipientRequest]


class SignatureRequest(BaseModel):
    signature: str


class ReleaseSignatureRequest(BaseModel):
    signatures: List[str] = Field(default_factory=list)


def _token_mint(token: str, requested_mint: Optional[str]) -> str:
    token = token.upper()
    known = {
        "USDC": settings.USDC_MINT,
        "USDT": settings.USDT_MINT,
    }
    if token not in known:
        raise HTTPException(status_code=400, detail="Escrow supports USDC and USDT")
    configured = (known[token] or "").strip()
    mint = (requested_mint or configured).strip()
    if not mint:
        raise HTTPException(
            status_code=400,
            detail=f"{token} is not configured on this network",
        )
    try:
        Pubkey.from_string(mint)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid token mint") from exc
    if configured and mint != configured:
        raise HTTPException(status_code=400, detail="Mint does not match the selected token")
    return mint


def _parse_release_at(raw: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid ISO releaseAt timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    if parsed <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Release time must be in the future")
    return parsed


def _validate_recipients(recipients: List[EscrowRecipientRequest]):
    if not recipients or len(recipients) > MAX_RECIPIENTS:
        raise HTTPException(
            status_code=400,
            detail=f"An escrow needs between 1 and {MAX_RECIPIENTS} recipients",
        )
    seen: set[str] = set()
    normalized = []
    total = 0
    for recipient in recipients:
        wallet = recipient.walletAddress.strip()
        try:
            Pubkey.from_string(wallet)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid recipient wallet address") from exc
        if wallet in seen:
            raise HTTPException(status_code=400, detail="Recipient wallets must be unique")
        seen.add(wallet)

        raw_amount = recipient.amountAtomic.strip()
        if not raw_amount.isdigit():
            raise HTTPException(status_code=400, detail="Recipient amounts must be integer atomic units")
        amount = int(raw_amount)
        if amount <= 0 or amount > U64_MAX:
            raise HTTPException(status_code=400, detail="Recipient amounts must be positive")
        total += amount
        if total > U64_MAX:
            raise HTTPException(status_code=400, detail="Escrow total exceeds u64")
        normalized.append(
            {
                "name": recipient.name.strip(),
                "walletAddress": wallet,
                "amountAtomic": str(amount),
            }
        )
    return normalized, total


async def _next_escrow_id(db: AsyncSession, user_id: UUID) -> str:
    for _ in range(8):
        candidate = secrets.randbits(63)
        if candidate == 0:
            continue
        existing = await db.execute(
            select(EscrowAgreement.id).where(
                EscrowAgreement.user_id == user_id,
                EscrowAgreement.escrow_id == str(candidate),
            )
        )
        if existing.scalars().first() is None:
            return str(candidate)
    raise HTTPException(status_code=500, detail="Could not allocate an escrow identifier")


def _addresses_for(depositor: str, escrow_id: str) -> tuple[Optional[str], Optional[str]]:
    try:
        escrow_address = solana_escrow.derive_escrow_address(depositor, int(escrow_id))
        return escrow_address, solana_escrow.derive_vault_address(escrow_address)
    except solana_escrow.EscrowNotConfigured:
        return None, None
    except (ValueError, TypeError):
        return None, None


def _timestamp(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.timestamp())


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _recipients(agreement: EscrowAgreement) -> list[dict]:
    try:
        value = json.loads(agreement.recipients_json)
    except Exception:
        return []
    return value if isinstance(value, list) else []


def _format_agreement(agreement: EscrowAgreement) -> dict:
    return {
        "id": str(agreement.id),
        "escrowId": agreement.escrow_id,
        "depositor": agreement.depositor,
        "title": agreement.title,
        "token": agreement.token,
        "mint": agreement.mint,
        "totalAmountAtomic": agreement.total_amount_atomic,
        "releasedAmountAtomic": agreement.released_amount_atomic,
        "releasedBitmap": agreement.released_bitmap,
        "releaseAt": _iso(agreement.release_at),
        "recipients": _recipients(agreement),
        "agreementHash": agreement.agreement_hash,
        "status": agreement.status,
        "onChainState": agreement.on_chain_state,
        "escrowAddress": agreement.escrow_address,
        "vaultAddress": agreement.vault_address,
        "programId": (settings.ESCROW_PROGRAM_ID or None),
        "initSignature": agreement.init_signature,
        "fundSignature": agreement.fund_signature,
        "lockSignature": agreement.lock_signature,
        "releaseSignature": agreement.release_signature,
        "releaseSignatures": (
            json.loads(agreement.release_signatures_json)
            if agreement.release_signatures_json
            else []
        ),
        "cancelSignature": agreement.cancel_signature,
        "refundSignature": agreement.refund_signature,
        "lastSyncedAt": _iso(agreement.last_synced_at),
        "failureReason": agreement.failure_reason,
        "createdAt": _iso(agreement.created_at),
        "updatedAt": _iso(agreement.updated_at),
    }


def _add_event(
    db: AsyncSession,
    agreement: EscrowAgreement,
    event_type: str,
    signature: Optional[str] = None,
    details: Optional[dict] = None,
) -> None:
    db.add(
        EscrowEvent(
            agreement_id=agreement.id,
            event_type=event_type,
            signature=signature,
            details_json=json.dumps(details) if details else None,
        )
    )


async def _get_agreement(
    agreement_id: str,
    current_user: User,
    db: AsyncSession,
) -> EscrowAgreement:
    try:
        uuid_id = UUID(agreement_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid escrow agreement ID") from exc

    result = await db.execute(
        select(EscrowAgreement).where(
            EscrowAgreement.id == uuid_id,
            EscrowAgreement.user_id == current_user.id,
        )
    )
    agreement = result.scalars().first()
    if agreement is None:
        raise HTTPException(status_code=404, detail="escrow_not_found")
    return agreement


def _require_program() -> None:
    try:
        solana_escrow.get_program_id()
    except solana_escrow.EscrowNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def _verify_signature(signature: str) -> None:
    if not await solana_escrow.verify_signature_confirmed(signature):
        raise HTTPException(
            status_code=400,
            detail="Transaction was not confirmed on-chain or did not succeed.",
        )


async def _load_on_chain(agreement: EscrowAgreement) -> solana_escrow.EscrowOnChain:
    if not agreement.escrow_address:
        raise HTTPException(status_code=409, detail="Escrow address is not initialized")
    escrow = await solana_escrow.fetch_escrow_account(agreement.escrow_address)
    if escrow is None:
        raise HTTPException(status_code=404, detail="Escrow account not found on-chain")
    return escrow


def _assert_commitments(agreement: EscrowAgreement, escrow: solana_escrow.EscrowOnChain) -> None:
    expected_recipients = [
        (item["walletAddress"], int(item["amountAtomic"]))
        for item in _recipients(agreement)
    ]
    checks = {
        "depositor": escrow.depositor,
        "mint": escrow.mint,
        "escrow_id": escrow.escrow_id,
        "total": escrow.total_amount,
        "release_at": escrow.release_at,
        "recipients": list(escrow.recipients),
    }
    expected = {
        "depositor": agreement.depositor,
        "mint": agreement.mint,
        "escrow_id": int(agreement.escrow_id),
        "total": int(agreement.total_amount_atomic),
        "release_at": _timestamp(agreement.release_at),
        "recipients": expected_recipients,
    }
    if checks["depositor"] != expected["depositor"]:
        raise HTTPException(status_code=409, detail="On-chain escrow depositor does not match")
    if checks["mint"] != expected["mint"]:
        raise HTTPException(status_code=409, detail="On-chain escrow mint does not match")
    if checks["escrow_id"] != expected["escrow_id"]:
        raise HTTPException(status_code=409, detail="On-chain escrow identifier does not match")
    if checks["total"] != expected["total"]:
        raise HTTPException(status_code=409, detail="On-chain escrow total does not match")
    if checks["release_at"] != expected["release_at"]:
        raise HTTPException(status_code=409, detail="On-chain release time does not match")
    if checks["recipients"] != expected["recipients"]:
        raise HTTPException(status_code=409, detail="On-chain recipients do not match")
    if agreement.agreement_hash:
        try:
            expected_hash = bytes.fromhex(agreement.agreement_hash)
        except ValueError:
            expected_hash = None
        if expected_hash is not None and escrow.agreement_hash != expected_hash:
            raise HTTPException(status_code=409, detail="On-chain agreement hash does not match")


def _sync_status(agreement: EscrowAgreement, escrow: solana_escrow.EscrowOnChain) -> None:
    agreement.on_chain_state = escrow.state
    agreement.released_amount_atomic = str(escrow.released_amount)
    agreement.released_bitmap = str(escrow.released_bitmap)
    agreement.last_synced_at = utc_now()
    agreement.status = escrow.state


@router.post("/agreements")
async def create_agreement(
    req: CreateEscrowAgreementRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    token = req.token.upper()
    mint = _token_mint(token, req.mint)
    release_at = _parse_release_at(req.releaseAt)
    recipients, total = _validate_recipients(req.recipients)
    escrow_id = await _next_escrow_id(db, current_user.id)
    agreement_id = uuid4()
    escrow_address, vault_address = _addresses_for(current_user.address, escrow_id)
    computed_hash = solana_escrow.agreement_hash(
        str(agreement_id),
        req.title,
        mint,
        str(total),
        release_at,
    )

    agreement = EscrowAgreement(
        id=agreement_id,
        user_id=current_user.id,
        depositor=current_user.address,
        escrow_id=escrow_id,
        title=req.title.strip(),
        token=token,
        mint=mint,
        total_amount_atomic=str(total),
        release_at=release_at,
        recipients_json=json.dumps(recipients),
        agreement_hash=computed_hash,
        status="draft",
        escrow_address=escrow_address,
        vault_address=vault_address,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(agreement)
    _add_event(
        db,
        agreement,
        "agreement_created",
        details={"recipientCount": len(recipients), "totalAmountAtomic": str(total)},
    )
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.get("/agreements")
async def list_agreements(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    result = await db.execute(
        select(EscrowAgreement)
        .where(EscrowAgreement.user_id == current_user.id)
        .order_by(EscrowAgreement.created_at.desc())
    )
    return [_format_agreement(item) for item in result.scalars().all()]


@router.get("/agreements/{agreement_id}")
async def get_agreement(
    agreement_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    return _format_agreement(await _get_agreement(agreement_id, current_user, db))


@router.post("/agreements/{agreement_id}/confirm-initialized")
async def confirm_initialized(
    agreement_id: str,
    req: SignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    await _verify_signature(req.signature)

    if not agreement.escrow_address:
        agreement.escrow_address, agreement.vault_address = _addresses_for(
            current_user.address, agreement.escrow_id
        )
    escrow = await _load_on_chain(agreement)
    if escrow.depositor != current_user.address:
        raise HTTPException(status_code=409, detail="On-chain escrow depositor does not match")
    _assert_commitments(agreement, escrow)

    agreement.init_signature = req.signature
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(
        db,
        agreement,
        "escrow_initialized",
        req.signature,
        {"escrow": escrow.address, "state": escrow.state},
    )
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/confirm-funded")
async def confirm_funded(
    agreement_id: str,
    req: SignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    await _verify_signature(req.signature)
    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    if escrow.state == "initialized":
        raise HTTPException(status_code=409, detail="Escrow is not funded on-chain")
    if escrow.state in ("funded", "locked") and agreement.vault_address:
        balance = await solana_escrow.fetch_vault_balance(agreement.vault_address)
        if balance != escrow.total_amount:
            raise HTTPException(
                status_code=409,
                detail="Escrow vault does not hold the exact committed amount",
            )

    agreement.fund_signature = req.signature
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(
        db,
        agreement,
        "escrow_funded",
        req.signature,
        {"vault": agreement.vault_address},
    )
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/confirm-locked")
async def confirm_locked(
    agreement_id: str,
    req: SignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    await _verify_signature(req.signature)
    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    if escrow.state not in ("locked", "released"):
        raise HTTPException(status_code=409, detail="Escrow is not locked on-chain")

    agreement.lock_signature = req.signature
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(db, agreement, "escrow_locked", req.signature, {"state": escrow.state})
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/confirm-release")
async def confirm_release(
    agreement_id: str,
    req: ReleaseSignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    signatures = [item for item in req.signatures if item.strip()]
    if not signatures:
        raise HTTPException(status_code=400, detail="At least one release signature is required")
    if len(signatures) > 32:
        raise HTTPException(status_code=400, detail="Too many release signatures")

    for signature in signatures:
        await _verify_signature(signature)

    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    if escrow.state not in ("locked", "released"):
        raise HTTPException(status_code=409, detail="Escrow is not releasable on-chain")
    if escrow.released_amount < int(agreement.released_amount_atomic):
        raise HTTPException(status_code=409, detail="On-chain release progress moved backwards")

    existing = json.loads(agreement.release_signatures_json or "[]")
    for signature in signatures:
        if signature not in existing:
            existing.append(signature)
    agreement.release_signatures_json = json.dumps(existing)
    agreement.release_signature = signatures[-1]
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(
        db,
        agreement,
        "escrow_released",
        signatures[-1],
        {
            "signatures": signatures,
            "releasedAmountAtomic": str(escrow.released_amount),
            "state": escrow.state,
        },
    )
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/confirm-cancel")
async def confirm_cancel(
    agreement_id: str,
    req: SignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    await _verify_signature(req.signature)
    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    if escrow.state != "cancelled":
        raise HTTPException(status_code=409, detail="Escrow is not cancelled on-chain")

    agreement.cancel_signature = req.signature
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(db, agreement, "escrow_cancelled", req.signature)
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/confirm-refund")
async def confirm_refund(
    agreement_id: str,
    req: SignatureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    await _verify_signature(req.signature)
    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    if escrow.state != "refunded":
        raise HTTPException(status_code=409, detail="Escrow is not refunded on-chain")
    if agreement.vault_address:
        balance = await solana_escrow.fetch_vault_balance(agreement.vault_address)
        if balance not in (None, 0):
            raise HTTPException(status_code=409, detail="Escrow vault still holds funds")

    agreement.refund_signature = req.signature
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(db, agreement, "escrow_refunded", req.signature)
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/sync")
async def sync_agreement(
    agreement_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _require_program()
    agreement = await _get_agreement(agreement_id, current_user, db)
    escrow = await _load_on_chain(agreement)
    _assert_commitments(agreement, escrow)
    _sync_status(agreement, escrow)
    agreement.updated_at = utc_now()
    _add_event(db, agreement, "escrow_synced", None, {"state": escrow.state})
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.post("/agreements/{agreement_id}/cancel-draft")
async def cancel_draft(
    agreement_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    agreement = await _get_agreement(agreement_id, current_user, db)
    if agreement.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft agreements can be cancelled")
    agreement.status = "cancelled"
    agreement.updated_at = utc_now()
    _add_event(db, agreement, "draft_cancelled")
    await db.commit()
    await db.refresh(agreement)
    return _format_agreement(agreement)


@router.get("/agreements/{agreement_id}/events")
async def list_events(
    agreement_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    agreement = await _get_agreement(agreement_id, current_user, db)
    result = await db.execute(
        select(EscrowEvent)
        .where(EscrowEvent.agreement_id == agreement.id)
        .order_by(EscrowEvent.created_at.asc())
    )
    return [
        {
            "id": str(event.id),
            "eventType": event.event_type,
            "signature": event.signature,
            "details": json.loads(event.details_json) if event.details_json else None,
            "createdAt": _iso(event.created_at),
        }
        for event in result.scalars().all()
    ]
