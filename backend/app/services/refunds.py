from datetime import timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import (
    AdminRole,
    AdminUser,
    Refund,
    RefundRail,
    RefundReasonCode,
    RefundStatus,
    utc_now,
)
from app.models.payment import (
    FiatPayment,
    FiatPaymentFlow,
    FiatPaymentStatus,
    PajOfframpOrder,
    PaymentIntent,
)
from app.models.site import Site
from app.models.site_collection import (
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
)
from app.models.user import User
from app.services.admin_auth import record_admin_audit
from app.services.payment import FossaPayError, FossaPayService
from app.services.site_memberships import record_site_audit
from app.services.trace import record_trace_event
from core.config import settings


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat().replace("+00:00", "Z")


def serialize_refund(refund: Refund) -> dict[str, Any]:
    return {
        "id": str(refund.id),
        "paymentIntentId": str(refund.payment_intent_id) if refund.payment_intent_id else None,
        "fiatPaymentId": str(refund.fiat_payment_id) if refund.fiat_payment_id else None,
        "pajOrderId": str(refund.paj_order_id) if refund.paj_order_id else None,
        "payoutFiatPaymentId": str(refund.payout_fiat_payment_id) if refund.payout_fiat_payment_id else None,
        "rail": refund.rail,
        "reasonCode": refund.reason_code,
        "reasonNote": refund.reason_note,
        "amountNgn": refund.amount_ngn,
        "amountAtomic": refund.amount_atomic,
        "tokenSymbol": refund.token_symbol,
        "destinationBankCode": refund.destination_bank_code,
        "destinationBankName": refund.destination_bank_name,
        "destinationAccountNumber": refund.destination_account_number,
        "destinationAccountName": refund.destination_account_name,
        "destinationWalletAddress": refund.destination_wallet_address,
        "txSignature": refund.tx_signature,
        "externalReference": refund.external_reference,
        "requiresDualApproval": bool(refund.requires_dual_approval),
        "status": refund.status,
        "failureReason": refund.failure_reason,
        "requestedByAdminId": str(refund.requested_by_admin_id) if refund.requested_by_admin_id else None,
        "requestedByUserId": str(refund.requested_by_user_id) if refund.requested_by_user_id else None,
        "siteId": str(refund.site_id) if refund.site_id else None,
        "collectionSubmissionId": str(refund.collection_submission_id) if refund.collection_submission_id else None,
        "approvedByAdminId": str(refund.approved_by_admin_id) if refund.approved_by_admin_id else None,
        "executedByAdminId": str(refund.executed_by_admin_id) if refund.executed_by_admin_id else None,
        "rejectedByAdminId": str(refund.rejected_by_admin_id) if refund.rejected_by_admin_id else None,
        "approvedAt": _utc_iso(refund.approved_at),
        "executedAt": _utc_iso(refund.executed_at),
        "completedAt": _utc_iso(refund.completed_at),
        "rejectedAt": _utc_iso(refund.rejected_at),
        "createdAt": _utc_iso(refund.created_at),
        "updatedAt": _utc_iso(refund.updated_at),
    }


def _extract_wallet_available_balance(wallet_data: dict[str, Any]) -> Decimal | None:
    for key in ("availableBalance", "balance", "available", "ngnBalance"):
        raw = wallet_data.get(key)
        if raw is not None and raw != "":
            try:
                return Decimal(str(raw))
            except Exception:
                continue
    return None


async def _revoke_collection_receipts_for_intent(
    db: AsyncSession,
    *,
    payment_intent_id: UUID | None,
    reason: str,
) -> None:
    """Revoke any issued site collection receipts tied to a fully refunded intent."""
    if payment_intent_id is None:
        return
    receipts = (
        await db.execute(
            select(SiteCollectionReceipt).where(
                SiteCollectionReceipt.payment_intent_id == payment_intent_id,
                SiteCollectionReceipt.status == "issued",
            )
        )
    ).scalars().all()
    now = utc_now()
    for receipt in receipts:
        receipt.status = "revoked"
        receipt.revoked_at = now
        receipt.revoked_reason = reason[:255]
        db.add(receipt)


async def create_site_collection_refund(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
    submission: SiteCollectionSubmission,
    actor: User,
    rail: str,
    reason_code: str,
    reason_note: str,
    amount_ngn: int | Decimal | None = None,
    destination_bank_code: str | None = None,
    destination_bank_name: str | None = None,
    destination_account_number: str | None = None,
    destination_account_name: str | None = None,
    destination_wallet_address: str | None = None,
    tx_signature: str | None = None,
    external_reference: str | None = None,
) -> Refund:
    """Hybrid site-owner collection refund:
    - external_manual / onchain_verified: immediately records completed refund & revokes receipt.
    - fossapay_payout: queues a verified NGN bank payout refund request for Veil Admin Ops.
    """
    if collection.site_id != site.id or submission.collection_id != collection.id:
        raise HTTPException(status_code=404, detail="Collection submission not found.")

    valid_rails = {r.value for r in RefundRail}
    if rail not in valid_rails:
        raise HTTPException(status_code=400, detail="Unsupported refund rail.")

    valid_reasons = {r.value for r in RefundReasonCode}
    if reason_code not in valid_reasons:
        raise HTTPException(status_code=400, detail="Unsupported refund reason code.")

    note_clean = (reason_note or "").strip()
    if len(note_clean) < 3:
        raise HTTPException(status_code=400, detail="Provide a brief refund reason note.")

    if submission.payment_intent_id is None:
        raise HTTPException(
            status_code=409,
            detail="Only paid online submissions can be refunded.",
        )

    intent = (
        await db.execute(
            select(PaymentIntent)
            .where(PaymentIntent.id == submission.payment_intent_id)
            .with_for_update()
        )
    ).scalars().first()
    if intent is None or intent.status not in {"funded", "claimed"}:
        raise HTTPException(
            status_code=409,
            detail="Only confirmed paid submissions can be refunded.",
        )

    checkout = (
        await db.execute(
            select(FiatPayment)
            .where(
                FiatPayment.payment_intent_id == intent.id,
                FiatPayment.flow == FiatPaymentFlow.CHECKOUT.value,
                FiatPayment.status == FiatPaymentStatus.COMPLETED.value,
            )
            .order_by(FiatPayment.created_at.desc())
            .with_for_update()
        )
    ).scalars().first()

    collected_ngn = Decimal(
        str(
            (checkout.received_amount or checkout.amount)
            if checkout is not None
            else (intent.amount_ngn or collection.amount_ngn)
        )
    )
    requested_dec = (
        Decimal(str(amount_ngn))
        if amount_ngn is not None
        else collected_ngn.to_integral_value(rounding=ROUND_DOWN)
    )
    if not requested_dec.is_finite() or requested_dec != requested_dec.to_integral_value() or requested_dec < 1:
        raise HTTPException(
            status_code=400,
            detail="Refund amount must be a whole-NGN integer of at least ₦1.",
        )

    existing_refunds = (
        await db.execute(
            select(Refund).where(
                Refund.payment_intent_id == intent.id,
                Refund.status.notin_(
                    (RefundStatus.REJECTED.value, RefundStatus.FAILED.value)
                ),
            )
        )
    ).scalars().all()
    already_refunded = sum(
        (Decimal(r.amount_ngn or "0") for r in existing_refunds), Decimal("0")
    )
    if already_refunded + requested_dec > collected_ngn:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Refund exceeds collected amount (collected ₦{int(collected_ngn):,}, "
                f"already active/refunded ₦{int(already_refunded):,})."
            ),
        )

    resolved_amount_ngn = str(int(requested_dec))
    now = utc_now()

    if rail == RefundRail.FOSSAPAY_PAYOUT.value:
        if checkout is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This submission was not paid via FossaPay bank transfer. "
                    "Use Direct / Manual Refund or On-Chain Refund instead."
                ),
            )
        if not (
            destination_bank_code
            and destination_bank_name
            and destination_account_number
            and destination_account_name
        ):
            raise HTTPException(
                status_code=400,
                detail="Destination bank code, bank name, account number, and account name are required for FossaPay refund requests.",
            )
        requires_dual = requested_dec > Decimal(settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN)
        refund = Refund(
            payment_intent_id=intent.id,
            fiat_payment_id=checkout.id,
            site_id=site.id,
            collection_submission_id=submission.id,
            rail=rail,
            reason_code=reason_code,
            reason_note=note_clean,
            amount_ngn=resolved_amount_ngn,
            destination_bank_code=destination_bank_code.strip(),
            destination_bank_name=destination_bank_name.strip(),
            destination_account_number=destination_account_number.strip(),
            destination_account_name=destination_account_name.strip(),
            idempotency_key=f"site-refund:{uuid4().hex}",
            requires_dual_approval=requires_dual,
            status=RefundStatus.REQUESTED.value,
            requested_by_user_id=actor.id,
        )
        db.add(refund)
        await db.flush()

        await record_trace_event(
            db,
            source="site_owner",
            event_type="refund_requested",
            summary=f"Site owner requested FossaPay refund of ₦{int(requested_dec):,} for {collection.name}",
            status="info",
            payment_intent_id=intent.id,
            fiat_payment_id=checkout.id,
            refund_id=refund.id,
            actor_type="user",
            actor_id=str(actor.id),
            details={
                "siteId": str(site.id),
                "collectionId": str(collection.id),
                "submissionId": str(submission.id),
                "reasonCode": reason_code,
                "amountNgn": resolved_amount_ngn,
            },
        )
        await record_site_audit(
            db,
            site_id=site.id,
            collection_id=collection.id,
            actor_type="user",
            actor_id=str(actor.id),
            action="collection_refund_requested",
            target_type="refund",
            target_id=str(refund.id),
            details={
                "submission_id": str(submission.id),
                "rail": rail,
                "amount_ngn": resolved_amount_ngn,
                "reason_code": reason_code,
            },
        )
    else:
        if rail == RefundRail.ONCHAIN_VERIFIED.value and not (tx_signature or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Transaction signature is required when recording an on-chain refund.",
            )
        ref_value = (external_reference or "").strip() or (
            f"site-manual-{str(submission.id)[:8]}"
            if rail == RefundRail.EXTERNAL_MANUAL.value
            else None
        )
        refund = Refund(
            payment_intent_id=intent.id,
            fiat_payment_id=checkout.id if checkout else None,
            site_id=site.id,
            collection_submission_id=submission.id,
            rail=rail,
            reason_code=reason_code,
            reason_note=note_clean,
            amount_ngn=resolved_amount_ngn,
            destination_wallet_address=destination_wallet_address.strip() if destination_wallet_address else None,
            tx_signature=tx_signature.strip() if tx_signature else None,
            external_reference=ref_value,
            idempotency_key=f"site-refund:{uuid4().hex}",
            requires_dual_approval=False,
            status=RefundStatus.COMPLETED.value,
            requested_by_user_id=actor.id,
            executed_at=now,
            completed_at=now,
        )
        db.add(refund)
        await db.flush()

        await _revoke_collection_receipts_for_intent(
            db,
            payment_intent_id=intent.id,
            reason=f"Refunded ({reason_code}): {note_clean}",
        )
        await record_trace_event(
            db,
            source="site_owner",
            event_type="refund_completed",
            summary=f"Site owner recorded direct refund of ₦{int(requested_dec):,} for {collection.name}",
            status="ok",
            payment_intent_id=intent.id,
            fiat_payment_id=checkout.id if checkout else None,
            refund_id=refund.id,
            actor_type="user",
            actor_id=str(actor.id),
            details={
                "siteId": str(site.id),
                "collectionId": str(collection.id),
                "submissionId": str(submission.id),
                "rail": rail,
                "reasonCode": reason_code,
                "amountNgn": resolved_amount_ngn,
                "externalReference": ref_value,
                "txSignature": refund.tx_signature,
            },
        )
        await record_site_audit(
            db,
            site_id=site.id,
            collection_id=collection.id,
            actor_type="user",
            actor_id=str(actor.id),
            action="collection_submission_refunded",
            target_type="refund",
            target_id=str(refund.id),
            details={
                "submission_id": str(submission.id),
                "rail": rail,
                "amount_ngn": resolved_amount_ngn,
                "reason_code": reason_code,
                "external_reference": ref_value,
                "tx_signature": refund.tx_signature,
            },
        )

    await db.commit()
    await db.refresh(refund)
    return refund


async def create_refund_request(
    db: AsyncSession,
    *,
    admin: AdminUser,
    rail: str,
    reason_code: str,
    reason_note: str,
    payment_intent_id: UUID | None = None,
    fiat_payment_id: UUID | None = None,
    paj_order_id: UUID | None = None,
    amount_ngn: int | Decimal | None = None,
    amount_atomic: str | None = None,
    token_symbol: str | None = None,
    destination_bank_code: str | None = None,
    destination_bank_name: str | None = None,
    destination_account_number: str | None = None,
    destination_account_name: str | None = None,
    destination_wallet_address: str | None = None,
    tx_signature: str | None = None,
    external_reference: str | None = None,
    ip_address: str | None = None,
) -> Refund:
    if payment_intent_id is None and fiat_payment_id is None and paj_order_id is None:
        raise HTTPException(
            status_code=400,
            detail="Provide at least one paymentIntentId, fiatPaymentId, or pajOrderId.",
        )

    intent: PaymentIntent | None = None
    if payment_intent_id is not None:
        intent = (
            await db.execute(
                select(PaymentIntent)
                .where(PaymentIntent.id == payment_intent_id)
                .with_for_update()
            )
        ).scalars().first()
        if intent is None:
            raise HTTPException(status_code=404, detail="intent_not_found")

    checkout: FiatPayment | None = None
    if fiat_payment_id is not None:
        checkout = (
            await db.execute(
                select(FiatPayment)
                .where(FiatPayment.id == fiat_payment_id)
                .with_for_update()
            )
        ).scalars().first()
        if checkout is None:
            raise HTTPException(status_code=404, detail="fiat_payment_not_found")
        if intent is None and checkout.payment_intent_id is not None:
            intent = await db.get(PaymentIntent, checkout.payment_intent_id)

    paj_order: PajOfframpOrder | None = None
    if paj_order_id is not None:
        paj_order = await db.get(PajOfframpOrder, paj_order_id)
        if paj_order is None:
            raise HTTPException(status_code=404, detail="paj_offramp_not_found")
        if intent is None and paj_order.payment_intent_id is not None:
            intent = await db.get(PaymentIntent, paj_order.payment_intent_id)

    resolved_amount_ngn: str | None = None
    requires_dual = False

    if rail == RefundRail.FOSSAPAY_PAYOUT.value:
        if checkout is None and intent is not None:
            checkout = (
                await db.execute(
                    select(FiatPayment)
                    .where(
                        FiatPayment.payment_intent_id == intent.id,
                        FiatPayment.flow == FiatPaymentFlow.CHECKOUT.value,
                        FiatPayment.status == FiatPaymentStatus.COMPLETED.value,
                    )
                    .order_by(FiatPayment.created_at.desc())
                    .with_for_update()
                )
            ).scalars().first()

        if checkout is None:
            raise HTTPException(
                status_code=409,
                detail="No completed FossaPay checkout found to refund via FossaPay payout.",
            )
        if checkout.flow != FiatPaymentFlow.CHECKOUT.value or checkout.status != FiatPaymentStatus.COMPLETED.value:
            raise HTTPException(
                status_code=409,
                detail="Only completed FossaPay checkouts can be refunded via payout.",
            )

        collected_ngn = Decimal(str(checkout.received_amount or checkout.amount))
        requested_dec = (
            Decimal(str(amount_ngn))
            if amount_ngn is not None
            else collected_ngn.to_integral_value(rounding=ROUND_DOWN)
        )
        if requested_dec != requested_dec.to_integral_value() or requested_dec < 1:
            raise HTTPException(
                status_code=400,
                detail="FossaPay refund amount must be a whole-NGN integer of at least ₦1.",
            )

        existing_refunds = (
            await db.execute(
                select(Refund).where(
                    Refund.fiat_payment_id == checkout.id,
                    Refund.status.notin_(
                        (RefundStatus.REJECTED.value, RefundStatus.FAILED.value)
                    ),
                )
            )
        ).scalars().all()
        already_refunded = sum(
            (Decimal(r.amount_ngn or "0") for r in existing_refunds), Decimal("0")
        )
        if already_refunded + requested_dec > collected_ngn:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Refund exceeds collected checkout amount (collected ₦{collected_ngn}, "
                    f"already active/completed ₦{already_refunded})."
                ),
            )

        if not (
            destination_bank_code
            and destination_bank_name
            and destination_account_number
            and destination_account_name
        ):
            raise HTTPException(
                status_code=400,
                detail="Verified destination bank details are required for FossaPay NGN refunds.",
            )

        resolved_amount_ngn = str(int(requested_dec))
        requires_dual = requested_dec > Decimal(settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN)
    else:
        if amount_ngn is not None:
            dec = Decimal(str(amount_ngn))
            if not dec.is_finite() or dec <= 0:
                raise HTTPException(status_code=400, detail="amountNgn must be positive")
            resolved_amount_ngn = str(dec)
            requires_dual = dec > Decimal(settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN)

    can_auto_approve = (
        not requires_dual
        and admin.role in (AdminRole.OPS_ADMIN.value, AdminRole.SUPER_ADMIN.value)
    )
    initial_status = RefundStatus.APPROVED.value if can_auto_approve else RefundStatus.REQUESTED.value

    resolved_site_id: UUID | None = None
    resolved_submission_id: UUID | None = None
    if intent is not None and intent.site_collection_id is not None:
        col = await db.get(SiteCollection, intent.site_collection_id)
        if col is not None:
            resolved_site_id = col.site_id
        sub = (
            await db.execute(
                select(SiteCollectionSubmission).where(
                    SiteCollectionSubmission.payment_intent_id == intent.id
                )
            )
        ).scalars().first()
        if sub is not None:
            resolved_submission_id = sub.id

    refund = Refund(
        payment_intent_id=intent.id if intent else payment_intent_id,
        fiat_payment_id=checkout.id if checkout else fiat_payment_id,
        paj_order_id=paj_order.id if paj_order else paj_order_id,
        site_id=resolved_site_id,
        collection_submission_id=resolved_submission_id,
        rail=rail,
        reason_code=reason_code,
        reason_note=reason_note.strip(),
        amount_ngn=resolved_amount_ngn,
        amount_atomic=amount_atomic,
        token_symbol=token_symbol,
        destination_bank_code=destination_bank_code.strip() if destination_bank_code else None,
        destination_bank_name=destination_bank_name.strip() if destination_bank_name else None,
        destination_account_number=destination_account_number.strip() if destination_account_number else None,
        destination_account_name=destination_account_name.strip() if destination_account_name else None,
        destination_wallet_address=destination_wallet_address.strip() if destination_wallet_address else None,
        tx_signature=tx_signature.strip() if tx_signature else None,
        external_reference=external_reference.strip() if external_reference else None,
        idempotency_key=f"refund:{uuid4().hex}",
        requires_dual_approval=requires_dual,
        status=initial_status,
        requested_by_admin_id=admin.id,
        approved_by_admin_id=admin.id if can_auto_approve else None,
        approved_at=utc_now() if can_auto_approve else None,
    )
    db.add(refund)
    await db.flush()

    await record_trace_event(
        db,
        source="admin",
        event_type="refund_requested",
        summary=(
            f"Refund requested ({rail}, ₦{resolved_amount_ngn or 'n/a'}) — "
            f"{'dual-approval required' if requires_dual else 'ready to execute'}"
        ),
        status="info",
        payment_intent_id=refund.payment_intent_id,
        fiat_payment_id=refund.fiat_payment_id,
        paj_order_id=refund.paj_order_id,
        refund_id=refund.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={
            "rail": rail,
            "reasonCode": reason_code,
            "reasonNote": reason_note,
            "amountNgn": resolved_amount_ngn,
            "requiresDualApproval": requires_dual,
        },
    )
    await record_admin_audit(
        db,
        action="refund_requested",
        resource_type="refund",
        resource_id=str(refund.id),
        admin=admin,
        reason=reason_note,
        ip_address=ip_address,
        after=serialize_refund(refund),
    )
    await db.commit()
    await db.refresh(refund)
    return refund


async def approve_refund(
    db: AsyncSession,
    *,
    refund: Refund,
    admin: AdminUser,
    note: str | None = None,
    ip_address: str | None = None,
) -> Refund:
    if refund.status != RefundStatus.REQUESTED.value:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot approve refund in status '{refund.status}'.",
        )
    if refund.requires_dual_approval and refund.requested_by_admin_id == admin.id:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Dual-control policy requires a different admin to approve refunds above "
                f"₦{settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN:,}."
            ),
        )

    before = serialize_refund(refund)
    refund.status = RefundStatus.APPROVED.value
    refund.approved_by_admin_id = admin.id
    refund.approved_at = utc_now()
    refund.updated_at = utc_now()
    db.add(refund)

    await record_trace_event(
        db,
        source="admin",
        event_type="refund_approved",
        summary=f"Refund {refund.id} approved by {admin.email or admin.wallet_address}",
        status="ok",
        payment_intent_id=refund.payment_intent_id,
        fiat_payment_id=refund.fiat_payment_id,
        paj_order_id=refund.paj_order_id,
        refund_id=refund.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"note": note},
    )
    await record_admin_audit(
        db,
        action="refund_approved",
        resource_type="refund",
        resource_id=str(refund.id),
        admin=admin,
        reason=note or refund.reason_note,
        ip_address=ip_address,
        before=before,
        after=serialize_refund(refund),
    )
    await db.commit()
    await db.refresh(refund)
    return refund


async def reject_refund(
    db: AsyncSession,
    *,
    refund: Refund,
    admin: AdminUser,
    reason: str,
    ip_address: str | None = None,
) -> Refund:
    if refund.status not in (RefundStatus.REQUESTED.value, RefundStatus.APPROVED.value):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot reject refund in status '{refund.status}'.",
        )
    before = serialize_refund(refund)
    refund.status = RefundStatus.REJECTED.value
    refund.rejected_by_admin_id = admin.id
    refund.rejected_at = utc_now()
    refund.failure_reason = reason.strip()[:500]
    refund.updated_at = utc_now()
    db.add(refund)

    await record_trace_event(
        db,
        source="admin",
        event_type="refund_rejected",
        summary=f"Refund {refund.id} rejected: {reason}",
        status="warn",
        payment_intent_id=refund.payment_intent_id,
        fiat_payment_id=refund.fiat_payment_id,
        paj_order_id=refund.paj_order_id,
        refund_id=refund.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"reason": reason},
    )
    await record_admin_audit(
        db,
        action="refund_rejected",
        resource_type="refund",
        resource_id=str(refund.id),
        admin=admin,
        reason=reason,
        ip_address=ip_address,
        before=before,
        after=serialize_refund(refund),
    )
    await db.commit()
    await db.refresh(refund)
    return refund


async def execute_refund(
    db: AsyncSession,
    *,
    refund: Refund,
    admin: AdminUser,
    tx_signature: str | None = None,
    external_reference: str | None = None,
    note: str | None = None,
    ip_address: str | None = None,
) -> Refund:
    locked = (
        await db.execute(
            select(Refund).where(Refund.id == refund.id).with_for_update()
        )
    ).scalars().one()

    if locked.status == RefundStatus.REQUESTED.value:
        if locked.requires_dual_approval:
            raise HTTPException(
                status_code=409,
                detail="Refund exceeds dual-control threshold and must be approved by a second admin before execution.",
            )
        locked.status = RefundStatus.APPROVED.value
        locked.approved_by_admin_id = admin.id
        locked.approved_at = utc_now()

    if locked.status not in (RefundStatus.APPROVED.value, RefundStatus.FAILED.value):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot execute refund in status '{locked.status}'.",
        )

    before = serialize_refund(locked)

    if locked.rail == RefundRail.FOSSAPAY_PAYOUT.value:
        if not locked.amount_ngn or not locked.destination_bank_code or not locked.destination_account_number:
            raise HTTPException(status_code=400, detail="Refund is missing FossaPay destination details.")
        amount_int = int(Decimal(locked.amount_ngn))

        source_fp = (
            await db.get(FiatPayment, locked.fiat_payment_id)
            if locked.fiat_payment_id
            else None
        )
        source_pi = (
            await db.get(PaymentIntent, locked.payment_intent_id)
            if locked.payment_intent_id
            else None
        )
        target_user_id = admin.id
        if source_fp:
            target_user_id = source_fp.user_id
        elif source_pi:
            target_user_id = source_pi.user_id

        site: Site | None = None
        if locked.site_id is not None:
            site = await db.get(Site, locked.site_id)
        elif source_pi is not None and source_pi.site_collection_id is not None:
            col = await db.get(SiteCollection, source_pi.site_collection_id)
            if col is not None:
                site = await db.get(Site, col.site_id)

        use_site_wallet = bool(
            site is not None
            and site.fossapay_setup_status == "ready"
            and site.fossapay_wallet_id
            and source_fp is not None
            and source_fp.split_code
            and source_fp.split_code == site.fossapay_split_code
        )
        source_wallet_id = site.fossapay_wallet_id if use_site_wallet and site else None

        service = FossaPayService()
        try:
            if source_wallet_id:
                wallet = await service.get_fiat_wallet(source_wallet_id)
            else:
                wallet = await service.get_master_ngn_wallet()
        except FossaPayError as exc:
            wallet_label = "site FossaPay wallet" if source_wallet_id else "master NGN wallet"
            raise HTTPException(status_code=502, detail=f"Could not check {wallet_label}: {exc.message}") from exc

        available = _extract_wallet_available_balance(wallet)
        if available is not None and available < Decimal(amount_int):
            wallet_label = (
                f"site '{site.name}' FossaPay wallet" if source_wallet_id and site else "FossaPay master wallet"
            )
            raise HTTPException(
                status_code=409,
                detail=f"Insufficient {wallet_label} balance (available ₦{available}, required ₦{amount_int}).",
            )

        attempt_suffix = uuid4().hex[:6]
        payout_ref = f"REFUND-{locked.id.hex[:14]}-{attempt_suffix}"
        payout_idem = f"refund-exec:{locked.id}:{attempt_suffix}"

        locked.executed_by_admin_id = admin.id
        locked.executed_at = utc_now()
        locked.failure_reason = None
        locked.updated_at = utc_now()

        try:
            payout = await service.create_payout(
                db,
                user_id=target_user_id,
                payment_intent_id=locked.payment_intent_id,
                amount_ngn=amount_int,
                reference=payout_ref,
                bank_code=locked.destination_bank_code,
                bank_name=locked.destination_bank_name or "",
                account_name=locked.destination_account_name or "",
                account_number=locked.destination_account_number,
                remarks=f"Veil Refund ({locked.reason_code}): {locked.reason_note}"[:255],
                metadata={
                    "refundId": str(locked.id),
                    "paymentIntentId": str(locked.payment_intent_id) if locked.payment_intent_id else None,
                    "sourceFiatPaymentId": str(locked.fiat_payment_id) if locked.fiat_payment_id else None,
                    "siteId": str(site.id) if site else None,
                    "sourceWalletId": source_wallet_id or "master_wallet",
                },
                idempotency_key=payout_idem,
                source_wallet_id=source_wallet_id,
            )
            locked.payout_fiat_payment_id = payout.id
            if payout.status == FiatPaymentStatus.COMPLETED.value:
                locked.status = RefundStatus.COMPLETED.value
                locked.completed_at = utc_now()
            elif payout.status in (FiatPaymentStatus.FAILED.value, FiatPaymentStatus.REVERSED.value):
                locked.status = RefundStatus.FAILED.value
                locked.failure_reason = payout.failure_reason or f"FossaPay payout {payout.status}"
            else:
                locked.status = RefundStatus.PROCESSING.value
        except FossaPayError as exc:
            locked.status = RefundStatus.FAILED.value
            locked.failure_reason = exc.message[:500]
            db.add(locked)
            await record_trace_event(
                db,
                source="admin",
                event_type="refund_payout_failed",
                summary=f"Refund payout failed ({exc.status_code}): {exc.message}",
                status="error",
                payment_intent_id=locked.payment_intent_id,
                fiat_payment_id=locked.fiat_payment_id,
                refund_id=locked.id,
                actor_type="admin",
                actor_id=str(admin.id),
                details={"error": exc.message, "statusCode": exc.status_code},
            )
            await record_admin_audit(
                db,
                action="refund_execute_failed",
                resource_type="refund",
                resource_id=str(locked.id),
                admin=admin,
                reason=note or locked.reason_note,
                ip_address=ip_address,
                before=before,
                after=serialize_refund(locked),
                status="error",
            )
            await db.commit()
            raise HTTPException(
                status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
                detail=exc.message,
            ) from exc

        db.add(locked)
        await record_trace_event(
            db,
            source="admin",
            event_type="refund_payout_completed" if locked.status == RefundStatus.COMPLETED.value else "refund_payout_initiated",
            summary=f"Refund payout ₦{amount_int} to {locked.destination_bank_name} ({locked.status})",
            status="ok" if locked.status == RefundStatus.COMPLETED.value else "info",
            payment_intent_id=locked.payment_intent_id,
            fiat_payment_id=locked.payout_fiat_payment_id,
            refund_id=locked.id,
            actor_type="admin",
            actor_id=str(admin.id),
            details={"reference": payout_ref, "status": locked.status, "note": note},
        )
    elif locked.rail == RefundRail.ONCHAIN_VERIFIED.value:
        sig = (tx_signature or locked.tx_signature or "").strip()
        if not sig:
            raise HTTPException(status_code=400, detail="txSignature is required for onchain_verified refunds.")
        locked.tx_signature = sig
        locked.executed_by_admin_id = admin.id
        locked.executed_at = utc_now()
        locked.completed_at = utc_now()
        locked.status = RefundStatus.COMPLETED.value
        db.add(locked)
        await record_trace_event(
            db,
            source="admin",
            event_type="refund_onchain_recorded",
            summary=f"On-chain refund recorded ({sig[:12]}...)",
            status="ok",
            payment_intent_id=locked.payment_intent_id,
            paj_order_id=locked.paj_order_id,
            refund_id=locked.id,
            actor_type="admin",
            actor_id=str(admin.id),
            details={"txSignature": sig, "note": note},
        )
    else:
        ref = (external_reference or locked.external_reference or "").strip()
        if not ref:
            raise HTTPException(status_code=400, detail="externalReference is required for external_manual refunds.")
        locked.external_reference = ref
        if tx_signature:
            locked.tx_signature = tx_signature.strip()
        locked.executed_by_admin_id = admin.id
        locked.executed_at = utc_now()
        locked.completed_at = utc_now()
        locked.status = RefundStatus.COMPLETED.value
        db.add(locked)
        await record_trace_event(
            db,
            source="admin",
            event_type="refund_external_recorded",
            summary=f"External/manual refund recorded (ref={ref})",
            status="ok",
            payment_intent_id=locked.payment_intent_id,
            fiat_payment_id=locked.fiat_payment_id,
            paj_order_id=locked.paj_order_id,
            refund_id=locked.id,
            actor_type="admin",
            actor_id=str(admin.id),
            details={"externalReference": ref, "note": note},
        )

    if locked.status == RefundStatus.COMPLETED.value:
        await _revoke_collection_receipts_for_intent(
            db,
            payment_intent_id=locked.payment_intent_id,
            reason=f"Refunded ({locked.reason_code}): {locked.reason_note}",
        )

    await record_admin_audit(
        db,
        action="refund_executed",
        resource_type="refund",
        resource_id=str(locked.id),
        admin=admin,
        reason=note or locked.reason_note,
        ip_address=ip_address,
        before=before,
        after=serialize_refund(locked),
    )
    await db.commit()
    await db.refresh(locked)
    return locked


async def sync_refund_from_payout(db: AsyncSession, payout: FiatPayment) -> Refund | None:
    if payout.flow != FiatPaymentFlow.PAYOUT.value:
        return None
    refund = (
        await db.execute(
            select(Refund).where(Refund.payout_fiat_payment_id == payout.id)
        )
    ).scalars().first()
    if refund is None:
        return None

    changed = False
    if payout.status == FiatPaymentStatus.COMPLETED.value and refund.status != RefundStatus.COMPLETED.value:
        refund.status = RefundStatus.COMPLETED.value
        refund.completed_at = utc_now()
        refund.failure_reason = None
        changed = True
    elif payout.status in (FiatPaymentStatus.FAILED.value, FiatPaymentStatus.REVERSED.value) and refund.status != RefundStatus.FAILED.value:
        refund.status = RefundStatus.FAILED.value
        refund.failure_reason = payout.failure_reason or f"FossaPay payout {payout.status}"
        changed = True

    if changed:
        refund.updated_at = utc_now()
        db.add(refund)
        if refund.status == RefundStatus.COMPLETED.value:
            await _revoke_collection_receipts_for_intent(
                db,
                payment_intent_id=refund.payment_intent_id,
                reason=f"Refunded ({refund.reason_code}): {refund.reason_note}",
            )
        await record_trace_event(
            db,
            source="fossapay",
            event_type="refund_payout_synced",
            summary=f"Refund {refund.id} payout transitioned to {refund.status}",
            status="ok" if refund.status == RefundStatus.COMPLETED.value else "error",
            payment_intent_id=refund.payment_intent_id,
            fiat_payment_id=payout.id,
            refund_id=refund.id,
            details={"payoutStatus": payout.status, "failureReason": refund.failure_reason},
        )
        await db.commit()
        await db.refresh(refund)
    return refund
