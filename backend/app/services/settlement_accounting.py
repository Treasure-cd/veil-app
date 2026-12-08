"""Collection vs settlement accounting, Master Wallet audit, user wallet procurement, and scheduled payouts."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_DOWN
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import Refund, RefundStatus
from app.models.payment import (
    FiatPayment,
    FiatPaymentFlow,
    FiatPaymentStatus,
    MerchantBankAccount,
    PajOfframpOrder,
    PajOrderStatus,
    PaymentIntent,
    SettlementTarget,
    utc_now,
)
from app.models.user import User
from app.services.payment import FossaPayError, FossaPayService
from app.services.trace import record_trace_event


def _dec(value: str | int | Decimal | None) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


def _fmt_ngn(value: Decimal) -> str:
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.quantize(Decimal("0.01")).normalize(), "f")


def checkout_gross_and_net(checkout: FiatPayment) -> tuple[Decimal, Decimal, Decimal]:
    """Return (gross_collected, merchant_fee, net_receivable) for a completed checkout."""
    gross = _dec(checkout.received_amount) if _dec(checkout.received_amount) > 0 else _dec(checkout.amount)
    fee = _dec(checkout.fee)
    bearer = (checkout.fee_bearer or "customer").lower()
    if checkout.settlement_amount is not None and str(checkout.settlement_amount).strip() != "":
        net = _dec(checkout.settlement_amount)
        merchant_fee = max(Decimal("0"), gross - net) if bearer == "merchant" else Decimal("0")
    elif bearer == "merchant":
        merchant_fee = min(gross, max(Decimal("0"), fee))
        net = max(Decimal("0"), gross - merchant_fee)
    else:
        merchant_fee = Decimal("0")
        net = gross
    return gross, merchant_fee, net


async def provision_fossapay_wallet_for_entity(
    db: AsyncSession,
    *,
    entity: Any,
    profile: dict[str, Any],
    wallet_name: str,
    wallet_reference: str,
    split_name: str,
    customer_metadata: dict[str, str],
    gateway: FossaPayService | None = None,
) -> Any:
    """Provision a FossaPay customer, dedicated NGN wallet, and active 100% split idempotently."""
    fp = gateway or FossaPayService()

    async def _set_stage(stage: str) -> None:
        entity.fossapay_setup_status = stage
        entity.updated_at = utc_now()
        db.add(entity)
        await db.commit()
        await db.refresh(entity)

    def _http_err(exc: FossaPayError) -> HTTPException:
        code = exc.status_code if 400 <= exc.status_code < 500 else 502
        return HTTPException(status_code=code, detail=exc.message)

    entity.fossapay_consent_at = entity.fossapay_consent_at or utc_now()

    if not entity.fossapay_customer_id:
        await _set_stage("creating_customer")
        try:
            customer = await fp.create_customer(profile=profile, metadata=customer_metadata)
        except FossaPayError as exc:
            msg = exc.message.lower()
            ambiguous = exc.status_code >= 500 or exc.status_code == 409 or "duplicate" in msg or "already" in msg
            await _set_stage("needs_reconciliation" if ambiguous else "not_configured")
            raise _http_err(exc) from exc
        customer_id = customer.get("id")
        if not customer_id:
            await _set_stage("needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay did not return a customer ID; reconcile setup before retrying.",
            )
        entity.fossapay_customer_id = str(customer_id)
        await _set_stage("customer_created")

    if not entity.fossapay_wallet_id:
        if not entity.fossapay_wallet_reference:
            entity.fossapay_wallet_reference = wallet_reference
        await _set_stage("creating_wallet")
        try:
            wallet = await fp.create_fiat_wallet(
                customer_id=entity.fossapay_customer_id,
                wallet_name=wallet_name,
                wallet_reference=entity.fossapay_wallet_reference,
            )
        except FossaPayError as exc:
            msg = exc.message.lower()
            ambiguous = exc.status_code >= 500 or exc.status_code == 409 or "duplicate" in msg or "already" in msg
            await _set_stage("needs_reconciliation" if ambiguous else "customer_created")
            raise _http_err(exc) from exc
        wallet_id = wallet.get("walletId")
        account_number = wallet.get("accountNumber")
        bank_name = wallet.get("bankName")
        bank_code = wallet.get("bankCode")
        if not wallet_id or not account_number or not bank_name or not bank_code:
            await _set_stage("needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay returned incomplete wallet details; reconcile setup before retrying.",
            )
        entity.fossapay_wallet_id = str(wallet_id)
        entity.fossapay_bank_name = str(bank_name)
        entity.fossapay_bank_code = str(bank_code)
        entity.fossapay_account_number = str(account_number)
        await _set_stage("wallet_created")

    if not entity.fossapay_split_code:
        await _set_stage("creating_split")
        try:
            split = await fp.create_split(name=split_name)
        except FossaPayError as exc:
            msg = exc.message.lower()
            ambiguous = exc.status_code >= 500 or exc.status_code == 409 or "duplicate" in msg or "already" in msg
            await _set_stage("needs_reconciliation" if ambiguous else "wallet_created")
            raise _http_err(exc) from exc
        split_code = split.get("splitCode") or split.get("code")
        if not split_code:
            await _set_stage("needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay did not return a split code; reconcile setup before retrying.",
            )
        entity.fossapay_split_code = str(split_code)
        await _set_stage("split_created")

    await _set_stage("configuring_split")
    try:
        await fp.add_split_subaccount(
            split_code=entity.fossapay_split_code,
            wallet_id=entity.fossapay_wallet_id,
            allocation="100",
        )
        await _set_stage("activating_split")
        await fp.activate_split(split_code=entity.fossapay_split_code)
    except FossaPayError as exc:
        await _set_stage("needs_reconciliation")
        raise _http_err(exc) from exc

    await _set_stage("ready")
    return entity


async def compute_user_fiat_summary(db: AsyncSession, *, user_id: UUID) -> dict[str, Any]:
    """Compute collected vs settled NGN breakdown separated by Master Wallet vs Procured Wallet."""
    fiat_rows = (
        await db.execute(select(FiatPayment).where(FiatPayment.user_id == user_id))
    ).scalars().all()
    fiat_ids = [r.id for r in fiat_rows]
    user_intent_ids = list(
        (
            await db.execute(select(PaymentIntent.id).where(PaymentIntent.user_id == user_id))
        ).scalars().all()
    )
    paj_rows = (
        await db.execute(
            select(PajOfframpOrder).where(
                PajOfframpOrder.user_id == user_id,
                PajOfframpOrder.status == PajOrderStatus.COMPLETED.value,
            )
        )
    ).scalars().all()
    if fiat_ids or user_intent_ids:
        refund_rows = (
            await db.execute(
                select(Refund).where(
                    Refund.status == RefundStatus.COMPLETED.value,
                    (Refund.fiat_payment_id.in_(fiat_ids) if fiat_ids else False)
                    | (Refund.payment_intent_id.in_(user_intent_ids) if user_intent_ids else False),
                )
            )
        ).scalars().all()
    else:
        refund_rows = []

    master_gross = Decimal("0")
    master_fees = Decimal("0")
    master_net = Decimal("0")
    procured_gross = Decimal("0")
    procured_fees = Decimal("0")
    procured_net = Decimal("0")
    master_settled = Decimal("0")
    master_processing = Decimal("0")
    procured_settled = Decimal("0")
    payout_debited = Decimal("0")

    completed_master_checkout_intents: set[UUID] = set()
    completed_procured_checkout_intents: set[UUID] = set()

    for row in fiat_rows:
        if row.flow == FiatPaymentFlow.CHECKOUT.value and row.status == FiatPaymentStatus.COMPLETED.value:
            gross, m_fee, net = checkout_gross_and_net(row)
            if row.split_code:
                procured_gross += gross
                procured_fees += m_fee
                procured_net += net
                if row.payment_intent_id:
                    completed_procured_checkout_intents.add(row.payment_intent_id)
            else:
                master_gross += gross
                master_fees += m_fee
                master_net += net
                if row.payment_intent_id:
                    completed_master_checkout_intents.add(row.payment_intent_id)
        elif row.flow == FiatPaymentFlow.PAYOUT.value:
            amt = _dec(row.amount)
            deb = _dec(row.total_debited) if _dec(row.total_debited) > amt else amt
            if row.status == FiatPaymentStatus.COMPLETED.value:
                payout_debited += max(Decimal("0"), deb - amt)
                if row.source_wallet_id:
                    procured_settled += amt
                else:
                    master_settled += amt
            elif row.status in (FiatPaymentStatus.PENDING.value, FiatPaymentStatus.PROCESSING.value):
                if not row.source_wallet_id:
                    master_processing += amt

    paj_settled = sum((_dec(p.fiat_amount) for p in paj_rows), Decimal("0"))
    master_refunded = sum(
        (
            _dec(r.amount_ngn)
            for r in refund_rows
            if r.payment_intent_id is None or r.payment_intent_id not in completed_procured_checkout_intents
        ),
        Decimal("0"),
    )

    master_pending = max(Decimal("0"), master_net - master_settled - master_processing - master_refunded)
    procured_unsettled = max(Decimal("0"), procured_net - procured_settled)

    # Also count specific unsettled intents for clear "Settle now" UX
    eligible_intents = await find_unsettled_fiat_intents_for_user(db, user_id=user_id, include_procured=True)
    master_pending_count = sum(1 for item in eligible_intents if item["custodyMode"] == "master_wallet")
    procured_pending_count = sum(1 for item in eligible_intents if item["custodyMode"] == "procured_wallet")

    total_collected = master_gross + procured_gross + paj_settled
    total_settled = master_settled + procured_settled + paj_settled

    return {
        "grossCollectedNgn": _fmt_ngn(total_collected),
        "totalSettledNgn": _fmt_ngn(total_settled),
        "checkoutFeesNgn": _fmt_ngn(master_fees + procured_fees),
        "payoutFeesNgn": _fmt_ngn(payout_debited),
        "masterWallet": {
            "collectedGrossNgn": _fmt_ngn(master_gross),
            "checkoutFeesNgn": _fmt_ngn(master_fees),
            "netReceivableNgn": _fmt_ngn(master_net),
            "settledNgn": _fmt_ngn(master_settled),
            "processingNgn": _fmt_ngn(master_processing),
            "refundedNgn": _fmt_ngn(master_refunded),
            "pendingBalanceNgn": _fmt_ngn(master_pending),
            "pendingIntentCount": master_pending_count,
        },
        "procuredWallet": {
            "collectedGrossNgn": _fmt_ngn(procured_gross),
            "checkoutFeesNgn": _fmt_ngn(procured_fees),
            "netReceivableNgn": _fmt_ngn(procured_net),
            "settledNgn": _fmt_ngn(procured_settled),
            "heldBalanceNgn": _fmt_ngn(procured_unsettled),
            "pendingIntentCount": procured_pending_count,
        },
        "pajSettledNgn": _fmt_ngn(paj_settled),
    }


async def find_unsettled_fiat_intents_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    include_procured: bool = False,
) -> list[dict[str, Any]]:
    """Return funded fiat intents that have not yet been disbursed via a completed/active payout."""
    intents = (
        await db.execute(
            select(PaymentIntent)
            .where(
                PaymentIntent.user_id == user_id,
                PaymentIntent.settlement_target == SettlementTarget.FIAT.value,
                PaymentIntent.status == "funded",
                PaymentIntent.paid_via == "fossapay",
            )
            .order_by(PaymentIntent.created_at.asc())
        )
    ).scalars().all()
    if not intents:
        return []

    intent_ids = [i.id for i in intents]
    fiat_rows = (
        await db.execute(
            select(FiatPayment).where(FiatPayment.payment_intent_id.in_(intent_ids))
        )
    ).scalars().all()

    checkouts_by_intent: dict[UUID, list[FiatPayment]] = {}
    payouts_by_intent: dict[UUID, list[FiatPayment]] = {}
    for row in fiat_rows:
        if row.payment_intent_id is None:
            continue
        if row.flow == FiatPaymentFlow.CHECKOUT.value:
            checkouts_by_intent.setdefault(row.payment_intent_id, []).append(row)
        elif row.flow == FiatPaymentFlow.PAYOUT.value:
            payouts_by_intent.setdefault(row.payment_intent_id, []).append(row)

    # Also check batch payouts referenced via PaymentIntent.settled_by_payout_id
    batch_payout_ids = list({i.settled_by_payout_id for i in intents if i.settled_by_payout_id is not None})
    batch_payouts: dict[UUID, FiatPayment] = {}
    if batch_payout_ids:
        for p in (await db.execute(select(FiatPayment).where(FiatPayment.id.in_(batch_payout_ids)))).scalars().all():
            batch_payouts[p.id] = p

    items: list[dict[str, Any]] = []
    for intent in intents:
        # Never re-settle an intent covered by a completed/processing/pending direct or batch payout
        direct_payouts = payouts_by_intent.get(intent.id, [])
        if any(
            p.status in (FiatPaymentStatus.COMPLETED.value, FiatPaymentStatus.PENDING.value, FiatPaymentStatus.PROCESSING.value)
            for p in direct_payouts
        ):
            continue
        batch_p = batch_payouts.get(intent.settled_by_payout_id) if intent.settled_by_payout_id else None
        if batch_p and batch_p.status in (
            FiatPaymentStatus.COMPLETED.value,
            FiatPaymentStatus.PENDING.value,
            FiatPaymentStatus.PROCESSING.value,
        ):
            continue

        completed_chk = next(
            (c for c in checkouts_by_intent.get(intent.id, []) if c.status == FiatPaymentStatus.COMPLETED.value),
            None,
        )
        if completed_chk is None:
            continue

        is_split = bool(completed_chk.split_code)
        if is_split and not include_procured:
            continue
        # Site collection checkouts belong to the Site's FossaPay wallet, never swept as merchant personal master funds
        if intent.site_collection_id is not None:
            continue

        gross, fee, net = checkout_gross_and_net(completed_chk)
        whole_ngn = int(net.to_integral_value(rounding=ROUND_DOWN))
        if whole_ngn < 1:
            continue

        items.append(
            {
                "intent": intent,
                "checkout": completed_chk,
                "custodyMode": "procured_wallet" if is_split else "master_wallet",
                "grossNgn": gross,
                "feeNgn": fee,
                "netNgn": Decimal(whole_ngn),
                "wholeNgn": whole_ngn,
            }
        )
    return items


async def settle_pending_fiat_intents_for_user(
    db: AsyncSession,
    *,
    user: User,
    manual: bool = False,
    include_procured: bool = False,
    actor_address: str | None = None,
    actor_type: str = "merchant",
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Disburse accumulated unsettled fiat collections to the merchant's linked bank account."""
    if user.is_suspended:
        raise HTTPException(status_code=403, detail="Merchant account is suspended.")

    candidates = await find_unsettled_fiat_intents_for_user(
        db, user_id=user.id, include_procured=include_procured
    )
    if not candidates:
        return {"payoutsCreated": [], "settledIntentCount": 0, "totalSettledNgn": "0"}

    if not manual:
        if user.payout_mode != "scheduled":
            return {"payoutsCreated": [], "settledIntentCount": 0, "totalSettledNgn": "0"}
        interval = timedelta(days=7 if user.payout_schedule == "weekly" else 1)
        now = utc_now()
        if user.last_scheduled_payout_at and (now - user.last_scheduled_payout_at) < interval:
            return {"payoutsCreated": [], "settledIntentCount": 0, "totalSettledNgn": "0"}
        total_candidate_ngn = sum(c["wholeNgn"] for c in candidates)
        if user.payout_min_ngn > 0 and total_candidate_ngn < user.payout_min_ngn:
            return {"payoutsCreated": [], "settledIntentCount": 0, "totalSettledNgn": "0"}

    # Fallback default bank account for merchant
    default_bank = (
        await db.execute(
            select(MerchantBankAccount)
            .where(MerchantBankAccount.user_id == user.id)
            .order_by(MerchantBankAccount.is_default.desc(), MerchantBankAccount.created_at.desc())
        )
    ).scalars().first()

    # Group by (bank_account_id, source_wallet_id)
    groups: dict[tuple[UUID, str | None], list[dict[str, Any]]] = {}
    for c in candidates:
        intent: PaymentIntent = c["intent"]
        bank_id = intent.bank_account_id or (default_bank.id if default_bank else None)
        if bank_id is None:
            continue
        source_wallet_id = user.fossapay_wallet_id if c["custodyMode"] == "procured_wallet" else None
        if c["custodyMode"] == "procured_wallet" and not source_wallet_id:
            continue
        groups.setdefault((bank_id, source_wallet_id), []).append(c)

    if not groups:
        raise HTTPException(
            status_code=409,
            detail="Link a destination bank account before settling pending fiat collections.",
        )

    payouts_created: list[dict[str, Any]] = []
    settled_count = 0
    total_settled = 0
    fp = FossaPayService()

    for (bank_id, source_wallet_id), group_items in groups.items():
        bank = await db.get(MerchantBankAccount, bank_id)
        if bank is None or bank.user_id != user.id:
            continue
        batch_ngn = sum(item["wholeNgn"] for item in group_items)
        if batch_ngn < 1:
            continue
        intent_ids = [str(item["intent"].id) for item in group_items]
        reference = f"BATCH-{uuid4().hex[:18].upper()}"
        idempotency_key = f"batch-settle:{user.id}:{uuid4().hex[:12]}"
        first_intent_id = group_items[0]["intent"].id if len(group_items) == 1 else None

        payout = await fp.create_payout(
            db,
            user_id=user.id,
            payment_intent_id=first_intent_id,
            amount_ngn=batch_ngn,
            reference=reference,
            bank_code=bank.bank_code,
            bank_name=bank.bank_name,
            account_name=bank.account_name,
            account_number=bank.account_number,
            remarks=f"Veil batch settlement ({len(group_items)} collections)"[:255],
            metadata={"intentIds": intent_ids, "batch": True, "sourceWalletId": source_wallet_id},
            idempotency_key=idempotency_key,
            source_wallet_id=source_wallet_id,
        )

        for item in group_items:
            it: PaymentIntent = item["intent"]
            it.settled_by_payout_id = payout.id
            it.updated_at = utc_now()
            db.add(it)
            await record_trace_event(
                db,
                source="fossapay",
                event_type="fossapay_batch_payout_initiated",
                summary=f"Settled ₦{item['wholeNgn']:,} in batch payout {reference} -> {bank.bank_name}",
                status="ok" if payout.status == FiatPaymentStatus.COMPLETED.value else "info",
                payment_intent_id=it.id,
                fiat_payment_id=payout.id,
                bank_account_id=bank.id,
                actor_address=actor_address,
                actor_type=actor_type,
                actor_id=actor_id or str(user.id),
                details={
                    "reference": reference,
                    "batchAmountNgn": batch_ngn,
                    "intentAmountNgn": item["wholeNgn"],
                    "sourceWalletId": source_wallet_id or "master_wallet",
                    "status": payout.status,
                },
            )

        settled_count += len(group_items)
        total_settled += batch_ngn
        payouts_created.append(
            {
                "id": str(payout.id),
                "reference": payout.reference,
                "amount": payout.amount,
                "status": payout.status,
                "sourceWalletId": payout.source_wallet_id,
                "intentIds": intent_ids,
            }
        )

    if settled_count > 0:
        user.last_scheduled_payout_at = utc_now()
        user.updated_at = utc_now()
        db.add(user)
        await db.commit()

    return {
        "payoutsCreated": payouts_created,
        "settledIntentCount": settled_count,
        "totalSettledNgn": str(total_settled),
    }


async def run_scheduled_payout_sweep(db: AsyncSession) -> dict[str, int]:
    """Run one background sweep for merchants configured with scheduled payouts."""
    scheduled_users = (
        await db.execute(
            select(User).where(
                User.payout_mode == "scheduled",
                User.is_suspended.is_(False),
            )
        )
    ).scalars().all()
    users_settled = 0
    intents_settled = 0
    for merchant in scheduled_users:
        try:
            res = await settle_pending_fiat_intents_for_user(
                db,
                user=merchant,
                manual=False,
                include_procured=True,
                actor_type="worker",
                actor_id="scheduled_payout_worker",
            )
            if res["settledIntentCount"] > 0:
                users_settled += 1
                intents_settled += res["settledIntentCount"]
        except HTTPException:
            continue
        except Exception:
            logger.exception("Scheduled payout sweep failed for merchant %s", merchant.id)
    return {"usersSettled": users_settled, "intentsSettled": intents_settled}


async def compute_admin_master_wallet_audit(db: AsyncSession) -> dict[str, Any]:
    """Reconcile Master Wallet inflows vs settlements vs live FossaPay master balance per merchant."""
    users = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    fiat_rows = (await db.execute(select(FiatPayment))).scalars().all()
    refund_rows = (
        await db.execute(select(Refund).where(Refund.status == RefundStatus.COMPLETED.value))
    ).scalars().all()

    user_by_id = {u.id: u for u in users}
    buckets: dict[UUID, dict[str, Any]] = {}

    def _bucket(uid: UUID) -> dict[str, Any]:
        if uid not in buckets:
            u = user_by_id.get(uid)
            buckets[uid] = {
                "userId": str(uid),
                "address": u.address if u else None,
                "email": u.email if u else None,
                "payoutMode": u.payout_mode if u else "immediate",
                "payoutSchedule": u.payout_schedule if u else None,
                "hasProcuredWallet": bool(u and u.fossapay_setup_status == "ready" and u.fossapay_wallet_id),
                "procuredWalletId": u.fossapay_wallet_id if u else None,
                "masterCollectedGross": Decimal("0"),
                "masterCheckoutFees": Decimal("0"),
                "masterNetReceivable": Decimal("0"),
                "masterSettled": Decimal("0"),
                "masterProcessing": Decimal("0"),
                "masterRefunded": Decimal("0"),
                "procuredCollectedGross": Decimal("0"),
                "procuredSettled": Decimal("0"),
                "checkoutCount": 0,
                "payoutCount": 0,
            }
        return buckets[uid]

    split_intents: set[UUID] = set()
    fiat_owner_by_id: dict[UUID, UUID] = {}
    intent_owner_by_id: dict[UUID, UUID] = {}
    for row in fiat_rows:
        fiat_owner_by_id[row.id] = row.user_id
        if row.payment_intent_id is not None:
            intent_owner_by_id[row.payment_intent_id] = row.user_id
        b = _bucket(row.user_id)
        if row.flow == FiatPaymentFlow.CHECKOUT.value and row.status == FiatPaymentStatus.COMPLETED.value:
            gross, m_fee, net = checkout_gross_and_net(row)
            b["checkoutCount"] += 1
            if row.split_code:
                b["procuredCollectedGross"] += gross
                if row.payment_intent_id:
                    split_intents.add(row.payment_intent_id)
            else:
                b["masterCollectedGross"] += gross
                b["masterCheckoutFees"] += m_fee
                b["masterNetReceivable"] += net
        elif row.flow == FiatPaymentFlow.PAYOUT.value:
            amt = _dec(row.amount)
            b["payoutCount"] += 1
            if row.source_wallet_id:
                if row.status == FiatPaymentStatus.COMPLETED.value:
                    b["procuredSettled"] += amt
            else:
                if row.status == FiatPaymentStatus.COMPLETED.value:
                    b["masterSettled"] += amt
                elif row.status in (FiatPaymentStatus.PENDING.value, FiatPaymentStatus.PROCESSING.value):
                    b["masterProcessing"] += amt

    missing_intent_ids = [
        ref.payment_intent_id
        for ref in refund_rows
        if ref.payment_intent_id is not None and ref.payment_intent_id not in intent_owner_by_id
    ]
    if missing_intent_ids:
        for it_id, it_uid in (
            await db.execute(
                select(PaymentIntent.id, PaymentIntent.user_id).where(
                    PaymentIntent.id.in_(missing_intent_ids)
                )
            )
        ).all():
            intent_owner_by_id[it_id] = it_uid

    for ref in refund_rows:
        owner_uid = (
            intent_owner_by_id.get(ref.payment_intent_id)
            if ref.payment_intent_id is not None
            else None
        ) or (
            fiat_owner_by_id.get(ref.fiat_payment_id)
            if ref.fiat_payment_id is not None
            else None
        )
        if owner_uid and (ref.payment_intent_id is None or ref.payment_intent_id not in split_intents):
            b = _bucket(owner_uid)
            b["masterRefunded"] += _dec(ref.amount_ngn)

    total_master_gross = Decimal("0")
    total_master_fees = Decimal("0")
    total_master_net = Decimal("0")
    total_master_settled = Decimal("0")
    total_master_processing = Decimal("0")
    total_master_refunded = Decimal("0")
    total_procured_gross = Decimal("0")
    total_procured_settled = Decimal("0")

    merchant_rows: list[dict[str, Any]] = []
    for b in buckets.values():
        liability = max(
            Decimal("0"),
            b["masterNetReceivable"] - b["masterSettled"] - b["masterProcessing"] - b["masterRefunded"],
        )
        total_master_gross += b["masterCollectedGross"]
        total_master_fees += b["masterCheckoutFees"]
        total_master_net += b["masterNetReceivable"]
        total_master_settled += b["masterSettled"]
        total_master_processing += b["masterProcessing"]
        total_master_refunded += b["masterRefunded"]
        total_procured_gross += b["procuredCollectedGross"]
        total_procured_settled += b["procuredSettled"]

        merchant_rows.append(
            {
                "userId": b["userId"],
                "address": b["address"],
                "email": b["email"],
                "payoutMode": b["payoutMode"],
                "payoutSchedule": b["payoutSchedule"],
                "hasProcuredWallet": b["hasProcuredWallet"],
                "procuredWalletId": b["procuredWalletId"],
                "masterCollectedGrossNgn": _fmt_ngn(b["masterCollectedGross"]),
                "masterCheckoutFeesNgn": _fmt_ngn(b["masterCheckoutFees"]),
                "masterNetReceivableNgn": _fmt_ngn(b["masterNetReceivable"]),
                "masterSettledNgn": _fmt_ngn(b["masterSettled"]),
                "masterProcessingNgn": _fmt_ngn(b["masterProcessing"]),
                "masterRefundedNgn": _fmt_ngn(b["masterRefunded"]),
                "masterPendingLiabilityNgn": _fmt_ngn(liability),
                "procuredCollectedGrossNgn": _fmt_ngn(b["procuredCollectedGross"]),
                "procuredSettledNgn": _fmt_ngn(b["procuredSettled"]),
                "checkoutCount": b["checkoutCount"],
                "payoutCount": b["payoutCount"],
            }
        )

    merchant_rows.sort(
        key=lambda m: (
            Decimal(m["masterPendingLiabilityNgn"]),
            Decimal(m["masterCollectedGrossNgn"]) + Decimal(m["procuredCollectedGrossNgn"]),
        ),
        reverse=True,
    )

    expected_liability = max(
        Decimal("0"),
        total_master_net - total_master_settled - total_master_processing - total_master_refunded,
    )

    live_balance: str | None = None
    live_currency = "NGN"
    live_error: str | None = None
    try:
        wallet_data = await FossaPayService().get_master_ngn_wallet()
        raw_bal = wallet_data.get("availableBalance") or wallet_data.get("balance")
        if raw_bal is not None:
            live_balance = str(raw_bal)
        live_currency = str(wallet_data.get("currency") or "NGN")
    except Exception as exc:
        live_error = str(exc)

    variance = (
        _fmt_ngn(_dec(live_balance) - expected_liability)
        if live_balance is not None
        else None
    )

    return {
        "masterWallet": {
            "liveAvailableBalance": live_balance,
            "currency": live_currency,
            "liveBalanceError": live_error,
            "collectedGrossNgn": _fmt_ngn(total_master_gross),
            "checkoutFeesNgn": _fmt_ngn(total_master_fees),
            "netReceivableNgn": _fmt_ngn(total_master_net),
            "settledOutNgn": _fmt_ngn(total_master_settled),
            "processingOutNgn": _fmt_ngn(total_master_processing),
            "refundedNgn": _fmt_ngn(total_master_refunded),
            "expectedLiabilityNgn": _fmt_ngn(expected_liability),
            "liveMinusLiabilityNgn": variance,
        },
        "procuredWallets": {
            "collectedGrossNgn": _fmt_ngn(total_procured_gross),
            "settledOutNgn": _fmt_ngn(total_procured_settled),
        },
        "merchants": merchant_rows,
    }
