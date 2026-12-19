import json
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import (
    AdminAuditLog,
    AdminBroadcast,
    AdminRole,
    AdminSession,
    AdminUser,
    PajWebhookEvent,
    ProviderApiLog,
    Refund,
    RefundRail,
    RefundReasonCode,
    RefundStatus,
)
from app.models.payment import (
    FiatPayment,
    FiatPaymentFlow,
    FiatPaymentStatus,
    FossaPayWebhookEvent,
    MerchantBankAccount,
    PajOfframpOrder,
    PajOrderStatus,
    PaymentIntent,
    PaymentTraceEvent,
    SettlementTarget,
    utc_now,
)
from app.models.payroll import PayrollGroup
from app.models.site import Site
from app.models.site_collection import SiteCollection, SiteCollectionSubmission, SiteSubscription
from app.models.user import User
from app.services.email_client import (
    EmailDeliveryError,
    EmailNotConfiguredError,
    is_email_configured,
    send_email,
)
from app.services.notifications import effective_notification_channel
from app.services.settlement_accounting import (
    assess_site_refund_affordability,
    compute_admin_master_wallet_audit,
    compute_site_accounting,
    settle_pending_fiat_intents_for_user,
)
from app.services.site_memberships import record_site_audit
from app.models.whatsapp import WhatsAppDecisionRecord, WhatsAppLink, WhatsAppOutboundMessage
from app.routers.dependencies import get_current_admin, require_admin_roles
from app.routers.payments import (
    _paj_expected_atomic,
    _query_pubkeys_for_transfer,
    _reconcile_intent_all_rails,
    _settle_fiat_intent_payout,
    format_bank_account,
    format_fiat_payment,
    format_paj_offramp,
    mark_intent_funded_from_paj,
    parse_uuid,
    verify_transfer,
    verify_umbra_deposit,
)
from app.services.admin_auth import (
    create_or_update_admin_user,
    record_admin_audit,
    serialize_admin_user,
)
from app.services.pajcash import PajCashError, PajCashService
from app.services.payment import FossaPayError, FossaPayService
from app.services.refunds import (
    approve_refund,
    create_refund_request,
    execute_refund,
    reject_refund,
    serialize_refund,
    sync_refund_from_payout,
)
from app.services.trace import compute_flow_assessment, record_trace_event
from app.services.whatsapp_client import send_whatsapp
from app.services.whatsapp_decision import format_decision_record
from app.services.whatsapp_linking import mask_phone
from app.services.whatsapp_notifications import notify_merchant_payment_received
from core.config import settings
from core.session import get_session

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(get_current_admin)],
)

_SUPPORT_OR_ABOVE = require_admin_roles(
    AdminRole.SUPPORT, AdminRole.OPS_ADMIN, AdminRole.SUPER_ADMIN
)
_OPS_OR_ABOVE = require_admin_roles(AdminRole.OPS_ADMIN, AdminRole.SUPER_ADMIN)
_SUPER_ONLY = require_admin_roles(AdminRole.SUPER_ADMIN)


def _client_ip(req: Request) -> str | None:
    forwarded = req.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return req.client.host[:64] if req.client else None


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat().replace("+00:00", "Z")


def _dec(value: str | Decimal | int | None) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


def _token_symbol(mint: str) -> str:
    if mint in settings.known_usdc_mints:
        return "USDC"
    if mint == settings.SOL_MINT:
        return "SOL"
    return "unknown"


def _token_amount(atomic: str, symbol: str) -> str:
    decimals = 6 if symbol == "USDC" else 9
    try:
        return format((Decimal(atomic) / (Decimal(10) ** decimals)).normalize(), "f")
    except Exception:
        return "0"


def _format_trace_event(event: PaymentTraceEvent) -> dict[str, Any]:
    details = None
    if event.details_json:
        try:
            details = json.loads(event.details_json)
        except Exception:
            details = {"raw": event.details_json}
    return {
        "id": str(event.id),
        "paymentIntentId": str(event.payment_intent_id) if event.payment_intent_id else None,
        "fiatPaymentId": str(event.fiat_payment_id) if event.fiat_payment_id else None,
        "pajOrderId": str(event.paj_order_id) if event.paj_order_id else None,
        "payrollGroupId": str(event.payroll_group_id) if event.payroll_group_id else None,
        "bankAccountId": str(event.bank_account_id) if event.bank_account_id else None,
        "refundId": str(event.refund_id) if event.refund_id else None,
        "siteId": str(event.site_id) if event.site_id else None,
        "source": event.source,
        "eventType": event.event_type,
        "status": event.status,
        "summary": event.summary,
        "details": details,
        "actorAddress": event.actor_address,
        "actorType": event.actor_type,
        "actorId": event.actor_id,
        "requestId": event.request_id,
        "createdAt": _utc_iso(event.created_at),
    }


def _format_provider_log(log: ProviderApiLog) -> dict[str, Any]:
    return {
        "id": str(log.id),
        "provider": log.provider,
        "method": log.method,
        "path": log.path,
        "httpStatus": log.http_status,
        "latencyMs": log.latency_ms,
        "success": bool(log.success),
        "errorMessage": log.error_message,
        "requestId": log.request_id,
        "paymentIntentId": str(log.payment_intent_id) if log.payment_intent_id else None,
        "pajOrderId": str(log.paj_order_id) if log.paj_order_id else None,
        "fiatPaymentId": str(log.fiat_payment_id) if log.fiat_payment_id else None,
        "bankAccountId": str(log.bank_account_id) if log.bank_account_id else None,
        "createdAt": _utc_iso(log.created_at),
    }


def _format_paj_webhook(event: PajWebhookEvent) -> dict[str, Any]:
    payload = None
    if event.payload_json:
        try:
            payload = json.loads(event.payload_json)
        except Exception:
            payload = {"raw": event.payload_json}
    return {
        "id": str(event.id),
        "pajOrderId": event.paj_order_id,
        "localOrderId": str(event.local_order_id) if event.local_order_id else None,
        "statusReported": event.status_reported,
        "txSignature": event.tx_signature,
        "signatureValid": bool(event.signature_valid),
        "matched": bool(event.matched),
        "headerTimestamp": event.header_timestamp,
        "payload": payload,
        "errorReason": event.error_reason,
        "requestId": event.request_id,
        "receivedAt": _utc_iso(event.received_at),
    }


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class AdminActionNoteRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)


class VerifySignatureRecoveryRequest(BaseModel):
    signature: str = Field(min_length=64, max_length=100)
    rail: Literal["direct", "paj", "umbra"] = "direct"
    pajOfframpOrderId: Optional[UUID] = None
    dryRun: bool = True
    ignoreExpiryWindow: bool = False
    note: Optional[str] = Field(default=None, max_length=500)


class ResolveAnomalyRequest(BaseModel):
    anomalyCode: Optional[str] = Field(default=None, max_length=64)
    note: str = Field(min_length=3, max_length=500)


class RefundBankEnquiryRequest(BaseModel):
    bankCode: str = Field(min_length=1, max_length=64)
    accountNumber: str = Field(min_length=10, max_length=20)
    amountNgn: Optional[int] = Field(default=None, ge=1)


class CreateRefundRequest(BaseModel):
    paymentIntentId: Optional[UUID] = None
    fiatPaymentId: Optional[UUID] = None
    pajOrderId: Optional[UUID] = None
    rail: RefundRail = RefundRail.FOSSAPAY_PAYOUT
    reasonCode: RefundReasonCode = RefundReasonCode.OTHER
    reasonNote: str = Field(min_length=3, max_length=500)
    amountNgn: Optional[Decimal] = Field(default=None, gt=0)
    amountAtomic: Optional[str] = Field(default=None, max_length=64)
    tokenSymbol: Optional[str] = Field(default=None, max_length=16)
    destinationBankCode: Optional[str] = Field(default=None, max_length=64)
    destinationBankName: Optional[str] = Field(default=None, max_length=199)
    destinationAccountNumber: Optional[str] = Field(default=None, max_length=64)
    destinationAccountName: Optional[str] = Field(default=None, max_length=199)
    destinationWalletAddress: Optional[str] = Field(default=None, max_length=64)
    txSignature: Optional[str] = Field(default=None, max_length=128)
    externalReference: Optional[str] = Field(default=None, max_length=128)
    autoExecute: bool = False


class ExecuteRefundRequest(BaseModel):
    txSignature: Optional[str] = Field(default=None, max_length=128)
    externalReference: Optional[str] = Field(default=None, max_length=128)
    note: Optional[str] = Field(default=None, max_length=500)


class RejectRefundRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class SuspendMerchantRequest(BaseModel):
    suspended: bool
    reason: Optional[str] = Field(default=None, max_length=500)


class UpdateMerchantEmailRequest(BaseModel):
    email: Optional[str] = Field(default=None, max_length=255)


class ReassignSiteRequest(BaseModel):
    ownerId: Optional[UUID] = None
    ownerEmail: Optional[str] = Field(default=None, max_length=255)
    ownerAddress: Optional[str] = Field(default=None, min_length=3, max_length=255)
    reason: Optional[str] = Field(default=None, max_length=500)


class CreateTeamAdminRequest(BaseModel):
    email: Optional[str] = Field(default=None, max_length=255)
    password: Optional[str] = Field(default=None, min_length=10, max_length=256)
    fullName: Optional[str] = Field(default=None, max_length=120)
    walletAddress: Optional[str] = Field(default=None, min_length=32, max_length=64)
    role: AdminRole = AdminRole.SUPPORT

    @field_validator("walletAddress")
    @classmethod
    def check_wallet(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        trimmed = v.strip()
        try:
            Pubkey.from_string(trimmed)
        except ValueError as exc:
            raise ValueError("Invalid Solana wallet address") from exc
        return trimmed


class UpdateTeamAdminRequest(BaseModel):
    role: Optional[AdminRole] = None
    isActive: Optional[bool] = None
    fullName: Optional[str] = Field(default=None, max_length=120)
    resetTotp: bool = False


# ---------------------------------------------------------------------------
# Flow loading & serialization helpers
# ---------------------------------------------------------------------------


async def _load_flow_context(db: AsyncSession, intents: list[PaymentIntent]):
    if not intents:
        return {}, {}, {}, {}, {}, {}, {}

    intent_ids = [intent.id for intent in intents]
    user_ids = list({intent.user_id for intent in intents})
    bank_ids = list({intent.bank_account_id for intent in intents if intent.bank_account_id})

    users = (
        await db.execute(select(User).where(User.id.in_(user_ids)))
    ).scalars().all()
    user_by_id = {u.id: u for u in users}

    banks = (
        await db.execute(
            select(MerchantBankAccount).where(MerchantBankAccount.id.in_(bank_ids))
        )
    ).scalars().all() if bank_ids else []
    bank_by_id = {b.id: b for b in banks}

    fiat_rows = (
        await db.execute(
            select(FiatPayment)
            .where(FiatPayment.payment_intent_id.in_(intent_ids))
            .order_by(FiatPayment.created_at.desc())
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

    paj_rows = (
        await db.execute(
            select(PajOfframpOrder)
            .where(PajOfframpOrder.payment_intent_id.in_(intent_ids))
            .order_by(PajOfframpOrder.updated_at.desc(), PajOfframpOrder.created_at.desc())
        )
    ).scalars().all()
    paj_by_intent: dict[UUID, list[PajOfframpOrder]] = {}
    for row in paj_rows:
        if row.payment_intent_id is None:
            continue
        paj_by_intent.setdefault(row.payment_intent_id, []).append(row)

    refund_rows = (
        await db.execute(
            select(Refund)
            .where(Refund.payment_intent_id.in_(intent_ids))
            .order_by(Refund.created_at.desc())
        )
    ).scalars().all()
    refunds_by_intent: dict[UUID, list[Refund]] = {}
    for ref in refund_rows:
        if ref.payment_intent_id is not None:
            refunds_by_intent.setdefault(ref.payment_intent_id, []).append(ref)

    trace_rows = (
        await db.execute(
            select(PaymentTraceEvent)
            .where(PaymentTraceEvent.payment_intent_id.in_(intent_ids))
            .order_by(PaymentTraceEvent.created_at.desc())
        )
    ).scalars().all()
    traces_by_intent: dict[UUID, list[PaymentTraceEvent]] = {}
    for event in trace_rows:
        if event.payment_intent_id is not None:
            traces_by_intent.setdefault(event.payment_intent_id, []).append(event)

    return (
        user_by_id,
        bank_by_id,
        checkouts_by_intent,
        payouts_by_intent,
        paj_by_intent,
        refunds_by_intent,
        traces_by_intent,
    )


def _serialize_flow_summary(
    intent: PaymentIntent,
    *,
    merchant: User | None,
    bank: MerchantBankAccount | None,
    checkouts: list[FiatPayment],
    payouts: list[FiatPayment],
    paj_orders: list[PajOfframpOrder],
    refunds: list[Refund],
    traces: list[PaymentTraceEvent],
) -> dict[str, Any]:
    assessment = compute_flow_assessment(
        intent,
        checkouts=checkouts,
        payouts=payouts,
        paj_orders=paj_orders,
        refunds=refunds,
    )
    primary_paj = assessment["primaryPaj"]
    latest_checkout = assessment["latestCheckout"]
    latest_payout = assessment["latestPayout"]
    symbol = primary_paj.token_symbol if (primary_paj and primary_paj.token_symbol) else _token_symbol(intent.mint)
    token_amount = (
        primary_paj.token_amount
        if (primary_paj and primary_paj.token_amount)
        else _token_amount(intent.amount_atomic, symbol)
    )

    return {
        "id": str(intent.id),
        "merchantRef": intent.merchant_ref,
        "memo": intent.memo,
        "merchantAddress": merchant.address if merchant else None,
        "merchantEmail": merchant.email if merchant else None,
        "recipientAddress": intent.recipient_address,
        "channel": intent.source or "web",
        "receiveMode": intent.receive_mode,
        "settlementTarget": intent.settlement_target,
        "allowFiatCheckout": intent.allow_fiat_checkout,
        "intentStatus": intent.status,
        "failureReason": intent.failure_reason,
        "paidVia": assessment["paidVia"],
        "settlementStatus": assessment["settlementStatus"],
        "refundStatus": assessment["refundStatus"],
        "refundedAmountNgn": assessment["refundedAmountNgn"],
        "amountNgn": intent.amount_ngn,
        "token": symbol,
        "tokenAmount": token_amount,
        "rateNgnPerToken": intent.rate_ngn_per_token,
        "fundSignature": intent.fund_signature,
        "claimSignature": intent.claim_signature,
        "bankAccount": format_bank_account(bank, is_owner=True) if bank else None,
        "latestCheckout": format_fiat_payment(latest_checkout, is_owner=True) if latest_checkout else None,
        "latestPayout": format_fiat_payment(latest_payout, is_owner=True) if latest_payout else None,
        "primaryPaj": format_paj_offramp(primary_paj, is_owner=True) if primary_paj else None,
        "anomalies": assessment["anomalies"],
        "recommendedAction": assessment["recommendedAction"],
        "traceCount": len(traces),
        "latestTrace": _format_trace_event(traces[0]) if traces else None,
        "createdAt": _utc_iso(intent.created_at),
        "updatedAt": _utc_iso(intent.updated_at),
        "expiresAt": _utc_iso(intent.expires_at),
    }


async def _build_flow_detail(db: AsyncSession, intent: PaymentIntent) -> dict[str, Any]:
    merchant = await db.get(User, intent.user_id)
    bank = await db.get(MerchantBankAccount, intent.bank_account_id) if intent.bank_account_id else None
    fiat_rows = (
        await db.execute(
            select(FiatPayment)
            .where(FiatPayment.payment_intent_id == intent.id)
            .order_by(FiatPayment.created_at.desc())
        )
    ).scalars().all()
    checkouts = [r for r in fiat_rows if r.flow == FiatPaymentFlow.CHECKOUT.value]
    payouts = [r for r in fiat_rows if r.flow == FiatPaymentFlow.PAYOUT.value]
    paj_orders = (
        await db.execute(
            select(PajOfframpOrder)
            .where(PajOfframpOrder.payment_intent_id == intent.id)
            .order_by(PajOfframpOrder.created_at.desc())
        )
    ).scalars().all()
    refunds = (
        await db.execute(
            select(Refund)
            .where(Refund.payment_intent_id == intent.id)
            .order_by(Refund.created_at.desc())
        )
    ).scalars().all()
    traces = (
        await db.execute(
            select(PaymentTraceEvent)
            .where(PaymentTraceEvent.payment_intent_id == intent.id)
            .order_by(PaymentTraceEvent.created_at.desc())
        )
    ).scalars().all()
    decision_record = (
        await db.execute(
            select(WhatsAppDecisionRecord).where(
                WhatsAppDecisionRecord.payment_intent_id == intent.id
            )
        )
    ).scalars().first()

    refs = [r.reference for r in fiat_rows if r.reference]
    webhook_events = (
        await db.execute(
            select(FossaPayWebhookEvent)
            .where(FossaPayWebhookEvent.reference.in_(refs))
            .order_by(FossaPayWebhookEvent.received_at.desc())
        )
    ).scalars().all() if refs else []

    paj_local_ids = [o.id for o in paj_orders]
    paj_webhooks = (
        await db.execute(
            select(PajWebhookEvent)
            .where(PajWebhookEvent.local_order_id.in_(paj_local_ids))
            .order_by(PajWebhookEvent.received_at.desc())
        )
    ).scalars().all() if paj_local_ids else []

    provider_logs = (
        await db.execute(
            select(ProviderApiLog)
            .where(ProviderApiLog.payment_intent_id == intent.id)
            .order_by(ProviderApiLog.created_at.desc())
            .limit(50)
        )
    ).scalars().all()

    summary = _serialize_flow_summary(
        intent,
        merchant=merchant,
        bank=bank,
        checkouts=checkouts,
        payouts=payouts,
        paj_orders=paj_orders,
        refunds=refunds,
        traces=traces,
    )
    summary["checkouts"] = [format_fiat_payment(c, is_owner=True) for c in checkouts]
    summary["payouts"] = [format_fiat_payment(p, is_owner=True) for p in payouts]
    summary["pajOrders"] = [format_paj_offramp(o, is_owner=True) for o in paj_orders]
    summary["refunds"] = [serialize_refund(r) for r in refunds]
    summary["webhookEvents"] = [
        {
            "eventId": w.event_id,
            "eventType": w.event_type,
            "reference": w.reference,
            "receivedAt": _utc_iso(w.received_at),
        }
        for w in webhook_events
    ]
    summary["pajWebhooks"] = [_format_paj_webhook(w) for w in paj_webhooks]
    summary["providerLogs"] = [_format_provider_log(p) for p in provider_logs]
    summary["traces"] = [_format_trace_event(t) for t in traces]
    summary["decisionRecord"] = (
        format_decision_record(decision_record) if decision_record else None
    )
    return summary


# ---------------------------------------------------------------------------
# Overview & Provider Health
# ---------------------------------------------------------------------------


@router.get("/overview")
async def admin_overview(db: AsyncSession = Depends(get_session)):
    intents = (
        await db.execute(select(PaymentIntent).order_by(PaymentIntent.created_at.desc()))
    ).scalars().all()
    (
        _,
        _,
        checkouts_by_intent,
        payouts_by_intent,
        paj_by_intent,
        refunds_by_intent,
        _,
    ) = await _load_flow_context(db, intents)

    total_volume_ngn = Decimal("0")
    settled_volume_ngn = Decimal("0")
    settling_volume_ngn = Decimal("0")
    status_counts = {
        "settled": 0,
        "settling": 0,
        "awaiting_claim": 0,
        "pending": 0,
        "expired": 0,
        "failed": 0,
    }
    rail_counts = {"fossapay": 0, "paj": 0, "crypto": 0, "unpaid": 0}
    anomaly_counts_by_code: dict[str, int] = {}
    anomalous_intents = 0

    for intent in intents:
        ngn = _dec(intent.amount_ngn)
        total_volume_ngn += ngn
        assessment = compute_flow_assessment(
            intent,
            checkouts=checkouts_by_intent.get(intent.id, []),
            payouts=payouts_by_intent.get(intent.id, []),
            paj_orders=paj_by_intent.get(intent.id, []),
            refunds=refunds_by_intent.get(intent.id, []),
        )
        s_status = assessment["settlementStatus"]
        status_counts[s_status] = status_counts.get(s_status, 0) + 1
        if s_status == "settled":
            settled_volume_ngn += ngn
        elif s_status in ("settling", "awaiting_claim"):
            settling_volume_ngn += ngn

        rail = assessment["paidVia"] or "unpaid"
        rail_counts[rail] = rail_counts.get(rail, 0) + 1

        if assessment["anomalies"]:
            anomalous_intents += 1
            for anomaly in assessment["anomalies"]:
                code = anomaly["code"]
                anomaly_counts_by_code[code] = anomaly_counts_by_code.get(code, 0) + 1

    all_refunds = (await db.execute(select(Refund))).scalars().all()
    refunded_volume_ngn = sum(
        (_dec(r.amount_ngn) for r in all_refunds if r.status == RefundStatus.COMPLETED.value),
        Decimal("0"),
    )
    pending_refund_count = sum(
        1
        for r in all_refunds
        if r.status in (RefundStatus.REQUESTED.value, RefundStatus.APPROVED.value, RefundStatus.PROCESSING.value)
    )

    paj_orders_all = (await db.execute(select(PajOfframpOrder))).scalars().all()
    paj_status_counts: dict[str, int] = {}
    for po in paj_orders_all:
        paj_status_counts[po.status] = paj_status_counts.get(po.status, 0) + 1

    unlinked_fiat_rows = (
        await db.execute(
            select(FiatPayment.id).where(FiatPayment.payment_intent_id.is_(None))
        )
    ).all()
    payroll_rows = (await db.execute(select(PayrollGroup.id))).all()
    all_users = (await db.execute(select(User.id))).all()
    all_admins = (await db.execute(select(AdminUser).where(AdminUser.is_active == True))).scalars().all()  # noqa: E712
    trace_total = len((await db.execute(select(PaymentTraceEvent.id))).all())

    return {
        "network": settings.SOLANA_NETWORK,
        "totalIntents": len(intents),
        "totalVolumeNgn": format(total_volume_ngn, "f"),
        "settledVolumeNgn": format(settled_volume_ngn, "f"),
        "inFlightVolumeNgn": format(settling_volume_ngn, "f"),
        "refundedVolumeNgn": format(refunded_volume_ngn, "f"),
        "pendingRefundCount": pending_refund_count,
        "dualApprovalThresholdNgn": settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN,
        "statusCounts": status_counts,
        "railCounts": rail_counts,
        "pajOrderCount": len(paj_orders_all),
        "pajStatusCounts": paj_status_counts,
        "anomalousIntentCount": anomalous_intents,
        "anomalyBreakdown": anomaly_counts_by_code,
        "unlinkedFiatCount": len(unlinked_fiat_rows),
        "payrollGroupCount": len(payroll_rows),
        "merchantCount": len(all_users),
        "adminCount": len(all_admins),
        "traceEventCount": trace_total,
    }


@router.get("/health/providers")
async def admin_provider_health():
    fossapay_status: dict[str, Any] = {"ok": False}
    t0 = time.monotonic()
    try:
        wallet = await FossaPayService().get_master_ngn_wallet()
        fossapay_status = {
            "ok": True,
            "latencyMs": int((time.monotonic() - t0) * 1000),
            "masterWallet": wallet,
        }
    except FossaPayError as exc:
        fossapay_status = {
            "ok": False,
            "latencyMs": int((time.monotonic() - t0) * 1000),
            "error": exc.message,
        }

    paj_status: dict[str, Any] = {"ok": False, "configured": bool(settings.PAJCASH_APIKEY)}
    t1 = time.monotonic()
    if settings.PAJCASH_APIKEY:
        try:
            rates = await PajCashService().get_rates("NGN")
            paj_status = {
                "ok": True,
                "configured": True,
                "latencyMs": int((time.monotonic() - t1) * 1000),
                "rates": rates,
            }
        except PajCashError as exc:
            paj_status = {
                "ok": False,
                "configured": True,
                "latencyMs": int((time.monotonic() - t1) * 1000),
                "error": exc.message,
            }

    solana_status: dict[str, Any] = {"ok": False, "network": settings.SOLANA_NETWORK}
    t2 = time.monotonic()
    try:
        async with AsyncClient(settings.SOLANA_RPC_URL) as client:
            slot_resp = await client.get_slot()
            solana_status = {
                "ok": True,
                "network": settings.SOLANA_NETWORK,
                "slot": slot_resp.value,
                "latencyMs": int((time.monotonic() - t2) * 1000),
            }
    except Exception as exc:
        solana_status = {
            "ok": False,
            "network": settings.SOLANA_NETWORK,
            "latencyMs": int((time.monotonic() - t2) * 1000),
            "error": str(exc),
        }

    return {
        "fossapay": fossapay_status,
        "pajcash": paj_status,
        "solana": solana_status,
    }


# ---------------------------------------------------------------------------
# Flows & Traces Inspector + Controls
# ---------------------------------------------------------------------------


@router.get("/flows")
async def list_admin_flows(
    status: Literal[
        "all",
        "anomalies",
        "settled",
        "settling",
        "awaiting_claim",
        "pending",
        "expired",
        "failed",
    ] = Query(default="all"),
    rail: Literal["all", "paj", "fossapay", "crypto", "unpaid"] = Query(default="all"),
    q: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_session),
):
    intents = (
        await db.execute(select(PaymentIntent).order_by(PaymentIntent.created_at.desc()))
    ).scalars().all()
    (
        user_by_id,
        bank_by_id,
        checkouts_by_intent,
        payouts_by_intent,
        paj_by_intent,
        refunds_by_intent,
        traces_by_intent,
    ) = await _load_flow_context(db, intents)

    needle = q.strip().lower() if q and q.strip() else None
    matched: list[dict[str, Any]] = []

    for intent in intents:
        checkouts = checkouts_by_intent.get(intent.id, [])
        payouts = payouts_by_intent.get(intent.id, [])
        paj_orders = paj_by_intent.get(intent.id, [])
        refunds = refunds_by_intent.get(intent.id, [])
        traces = traces_by_intent.get(intent.id, [])
        merchant = user_by_id.get(intent.user_id)
        bank = bank_by_id.get(intent.bank_account_id) if intent.bank_account_id else None
        row = _serialize_flow_summary(
            intent,
            merchant=merchant,
            bank=bank,
            checkouts=checkouts,
            payouts=payouts,
            paj_orders=paj_orders,
            refunds=refunds,
            traces=traces,
        )

        if status == "anomalies" and not row["anomalies"]:
            continue
        if status not in ("all", "anomalies") and row["settlementStatus"] != status:
            continue

        row_rail = row["paidVia"] or "unpaid"
        if rail != "all" and row_rail != rail:
            continue

        if needle:
            haystack = " ".join(
                str(part).lower()
                for part in (
                    row["id"],
                    row["merchantRef"],
                    row["memo"] or "",
                    row["merchantAddress"] or "",
                    row["merchantEmail"] or "",
                    row["recipientAddress"],
                    row["fundSignature"] or "",
                    row["claimSignature"] or "",
                    *(c.reference for c in checkouts),
                    *(c.account_number or "" for c in checkouts),
                    *(p.reference for p in payouts),
                    *(p.fossapay_id or "" for p in payouts),
                    *(o.paj_order_id or "" for o in paj_orders),
                    *(o.deposit_address or "" for o in paj_orders),
                    *(o.tx_signature or "" for o in paj_orders),
                )
            )
            if needle not in haystack:
                continue

        matched.append(row)

    total = len(matched)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": matched[offset : offset + limit],
    }


@router.get("/flows/{intent_id}")
async def get_admin_flow_detail(
    intent_id: str,
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")
    return await _build_flow_detail(db, intent)


@router.post("/flows/{intent_id}/reconcile")
async def admin_reconcile_flow(
    intent_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")

    prior_status = intent.status
    prior_paid_via = intent.paid_via
    intent, _, _, _, _ = await _reconcile_intent_all_rails(db, intent)
    await record_trace_event(
        db,
        source="admin",
        event_type="admin_reconcile",
        summary=f"Admin ran multi-rail reconcile ({prior_status} -> {intent.status})",
        status="ok",
        payment_intent_id=intent.id,
        actor_address=admin.wallet_address,
        actor_type="admin",
        actor_id=str(admin.id),
        details={
            "priorStatus": prior_status,
            "newStatus": intent.status,
            "priorPaidVia": prior_paid_via,
            "newPaidVia": intent.paid_via,
            "note": body.note if body else None,
        },
    )
    await record_admin_audit(
        db,
        action="flow_reconcile",
        resource_type="payment_intent",
        resource_id=str(intent.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
        before={"status": prior_status, "paidVia": prior_paid_via},
        after={"status": intent.status, "paidVia": intent.paid_via},
    )
    await db.commit()
    return await _build_flow_detail(db, intent)


@router.post("/flows/{intent_id}/verify-signature")
async def admin_verify_signature_recovery(
    intent_id: str,
    req: VerifySignatureRecoveryRequest,
    http_req: Request,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    if not req.dryRun and admin.role not in (AdminRole.OPS_ADMIN.value, AdminRole.SUPER_ADMIN.value):
        raise HTTPException(status_code=403, detail="Only ops_admin or super_admin can apply recovery signatures.")

    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")

    dup_row = (
        await db.execute(
            select(PaymentIntent.id).where(PaymentIntent.fund_signature == req.signature)
        )
    ).first()
    duplicate_intent_id = str(dup_row[0]) if dup_row else None

    target_address = intent.recipient_address
    target_mint = intent.mint
    target_atomic = intent.amount_atomic
    offramp_order: PajOfframpOrder | None = None

    if req.rail == "paj":
        if req.pajOfframpOrderId is not None:
            offramp_order = await db.get(PajOfframpOrder, req.pajOfframpOrderId)
            if not offramp_order or offramp_order.payment_intent_id != intent.id:
                raise HTTPException(status_code=404, detail="paj_offramp_not_found")
        else:
            offramp_order = (
                await db.execute(
                    select(PajOfframpOrder)
                    .where(PajOfframpOrder.payment_intent_id == intent.id)
                    .order_by(PajOfframpOrder.created_at.desc())
                )
            ).scalars().first()
        if offramp_order is None or not offramp_order.token_amount:
            raise HTTPException(
                status_code=400,
                detail="No Paj offramp order with token amount exists for this payment.",
            )
        target_address = offramp_order.deposit_address
        target_mint = offramp_order.mint
        target_atomic = str(
            int(
                (Decimal(offramp_order.token_amount) * (Decimal(10) ** offramp_order.token_decimals)).to_integral_value(
                    rounding=ROUND_DOWN
                )
            )
        )

    before_ts = None if req.ignoreExpiryWindow else intent.expires_at
    if req.rail == "umbra" or intent.receive_mode == "private":
        matched_with_memo = await verify_umbra_deposit(
            req.signature,
            target_mint,
            target_atomic,
            intent.created_at,
            before=before_ts,
        )
        matched_amount_only = matched_with_memo
    else:
        matched_with_memo = await verify_transfer(
            req.signature,
            target_mint,
            target_address,
            target_atomic,
            intent.created_at,
            expected_memo=f"veil:{intent.id}",
            before=before_ts,
        )
        matched_amount_only = (
            True
            if matched_with_memo
            else await verify_transfer(
                req.signature,
                target_mint,
                target_address,
                target_atomic,
                intent.created_at,
                expected_memo=None,
                before=before_ts,
            )
        )

    applied = False
    if not req.dryRun:
        if duplicate_intent_id and duplicate_intent_id != str(intent.id):
            raise HTTPException(status_code=409, detail=f"Signature already used on intent {duplicate_intent_id}")
        if not matched_amount_only:
            raise HTTPException(status_code=400, detail="On-chain transfer does not match mint, destination, amount, and time window.")
        if intent.status not in ("created", "failed"):
            raise HTTPException(status_code=409, detail=f"Cannot overwrite intent in status '{intent.status}'")

        prior_status = intent.status
        paid_via = "paj" if req.rail == "paj" else "crypto"
        intent.status = "funded"
        intent.failure_reason = None
        intent.fund_signature = req.signature
        intent.paid_via = paid_via
        intent.updated_at = utc_now()
        db.add(intent)
        if offramp_order is not None:
            offramp_order.tx_signature = req.signature
            if offramp_order.status == PajOrderStatus.INIT.value:
                offramp_order.status = PajOrderStatus.PROCESSING.value
            offramp_order.updated_at = utc_now()
            db.add(offramp_order)

        await record_trace_event(
            db,
            source="admin",
            event_type="admin_verify_signature",
            summary=f"Admin verified & applied {req.rail} signature {req.signature[:12]}...",
            status="ok",
            payment_intent_id=intent.id,
            paj_order_id=offramp_order.id if offramp_order else None,
            actor_address=admin.wallet_address,
            actor_type="admin",
            actor_id=str(admin.id),
            details={
                "signature": req.signature,
                "rail": req.rail,
                "matchedWithMemo": matched_with_memo,
                "ignoreExpiryWindow": req.ignoreExpiryWindow,
                "note": req.note,
            },
        )
        await record_admin_audit(
            db,
            action="flow_verify_signature",
            resource_type="payment_intent",
            resource_id=str(intent.id),
            admin=admin,
            reason=req.note,
            ip_address=_client_ip(http_req),
            before={"status": prior_status},
            after={"status": "funded", "paidVia": paid_via, "signature": req.signature},
        )
        await db.commit()
        await notify_merchant_payment_received(db, intent)
        applied = True

    return {
        "dryRun": req.dryRun,
        "applied": applied,
        "matchedWithMemo": matched_with_memo,
        "matchedWithoutMemo": matched_amount_only,
        "duplicateIntentId": duplicate_intent_id,
        "targetAddress": target_address,
        "targetMint": target_mint,
        "targetAtomic": target_atomic,
        "flow": await _build_flow_detail(db, intent),
    }


@router.post("/flows/{intent_id}/retry-payout")
async def admin_retry_fiat_payout(
    intent_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")
    if intent.settlement_target != SettlementTarget.FIAT.value or not intent.bank_account_id:
        raise HTTPException(status_code=409, detail="This payment is not configured for fiat bank settlement.")

    checkout = (
        await db.execute(
            select(FiatPayment)
            .where(
                FiatPayment.payment_intent_id == intent.id,
                FiatPayment.flow == FiatPaymentFlow.CHECKOUT.value,
                FiatPayment.status == FiatPaymentStatus.COMPLETED.value,
            )
            .order_by(FiatPayment.created_at.desc())
        )
    ).scalars().first()
    if checkout is None:
        raise HTTPException(status_code=409, detail="No completed FossaPay checkout exists to disburse from.")

    payout = await _settle_fiat_intent_payout(
        db,
        intent,
        checkout,
        allow_retry=True,
        actor_address=admin.email or admin.wallet_address,
    )
    await record_admin_audit(
        db,
        action="flow_retry_payout",
        resource_type="payment_intent",
        resource_id=str(intent.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
        after={"payoutId": str(payout.id) if payout else None, "status": payout.status if payout else "failed"},
        status="ok" if payout else "error",
        commit=True,
    )
    if payout is None:
        raise HTTPException(status_code=502, detail="Retry payout attempt failed; inspect trace log for FossaPay error.")
    return await _build_flow_detail(db, intent)


@router.post("/flows/{intent_id}/expire-checkout")
async def admin_expire_flow_checkout(
    intent_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")

    checkout = (
        await db.execute(
            select(FiatPayment)
            .where(
                FiatPayment.payment_intent_id == intent.id,
                FiatPayment.flow == FiatPaymentFlow.CHECKOUT.value,
                FiatPayment.status.in_(
                    (FiatPaymentStatus.PENDING.value, FiatPaymentStatus.PROCESSING.value)
                ),
            )
            .order_by(FiatPayment.created_at.desc())
        )
    ).scalars().first()
    if checkout is None:
        raise HTTPException(status_code=409, detail="No pending FossaPay checkout exists for this payment.")

    try:
        updated = await FossaPayService().expire_checkout(db, checkout)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FossaPayError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
            detail=exc.message,
        ) from exc

    await record_trace_event(
        db,
        source="admin",
        event_type="admin_checkout_expired",
        summary=f"Admin expired FossaPay checkout {updated.reference}",
        status="warn",
        payment_intent_id=intent.id,
        fiat_payment_id=updated.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"note": body.note if body else None},
    )
    await record_admin_audit(
        db,
        action="flow_expire_checkout",
        resource_type="fiat_payment",
        resource_id=str(updated.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
        after={"status": updated.status},
    )
    await db.commit()
    return await _build_flow_detail(db, intent)


@router.post("/flows/{intent_id}/resolve-anomaly")
async def admin_resolve_anomaly(
    intent_id: str,
    req: ResolveAnomalyRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")

    await record_trace_event(
        db,
        source="admin",
        event_type="admin_anomaly_note",
        summary=f"Ops resolution [{req.anomalyCode or 'general'}]: {req.note}",
        status="ok",
        payment_intent_id=intent.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"anomalyCode": req.anomalyCode, "note": req.note},
    )
    await record_admin_audit(
        db,
        action="flow_resolve_anomaly",
        resource_type="payment_intent",
        resource_id=str(intent.id),
        admin=admin,
        reason=req.note,
        ip_address=_client_ip(http_req),
        after={"anomalyCode": req.anomalyCode},
    )
    await db.commit()
    return await _build_flow_detail(db, intent)


@router.post("/flows/{intent_id}/notify-merchant")
async def admin_notify_merchant(
    intent_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(intent_id)
    intent = await db.get(PaymentIntent, uuid_id)
    if not intent:
        raise HTTPException(status_code=404, detail="intent_not_found")

    await notify_merchant_payment_received(db, intent)
    await record_trace_event(
        db,
        source="admin",
        event_type="admin_merchant_notified",
        summary="Admin re-sent merchant payment notification",
        status="info",
        payment_intent_id=intent.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"note": body.note if body else None},
    )
    await record_admin_audit(
        db,
        action="flow_notify_merchant",
        resource_type="payment_intent",
        resource_id=str(intent.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
    )
    await db.commit()
    return await _build_flow_detail(db, intent)


# ---------------------------------------------------------------------------
# Paj Cash Trace Layer & Controls
# ---------------------------------------------------------------------------


@router.get("/paj/orders")
async def list_admin_paj_orders(
    status: Optional[Literal["all", "INIT", "PROCESSING", "COMPLETED", "ERROR"]] = Query(default="all"),
    q: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_session),
):
    orders = (
        await db.execute(
            select(PajOfframpOrder).order_by(PajOfframpOrder.created_at.desc())
        )
    ).scalars().all()
    user_ids = list({o.user_id for o in orders})
    users = (
        await db.execute(select(User).where(User.id.in_(user_ids)))
    ).scalars().all() if user_ids else []
    user_by_id = {u.id: u for u in users}

    needle = q.strip().lower() if q and q.strip() else None
    matched: list[dict[str, Any]] = []
    for order in orders:
        if status and status != "all" and order.status != status:
            continue
        merchant = user_by_id.get(order.user_id)
        item = {
            **format_paj_offramp(order, is_owner=True),
            "merchantAddress": merchant.address if merchant else None,
            "merchantEmail": merchant.email if merchant else None,
        }
        if needle:
            haystack = " ".join(
                str(part).lower()
                for part in (
                    order.id,
                    order.paj_order_id or "",
                    order.payment_intent_id or "",
                    order.deposit_address,
                    order.tx_signature or "",
                    order.account_number,
                    order.bank_name or "",
                    merchant.address if merchant else "",
                    merchant.email or "" if merchant else "",
                )
            )
            if needle not in haystack:
                continue
        matched.append(item)

    return {
        "total": len(matched),
        "limit": limit,
        "offset": offset,
        "items": matched[offset : offset + limit],
    }


@router.get("/paj/orders/{order_id}")
async def get_admin_paj_order_detail(
    order_id: str,
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(order_id)
    order = await db.get(PajOfframpOrder, uuid_id)
    if not order:
        raise HTTPException(status_code=404, detail="paj_offramp_not_found")

    merchant = await db.get(User, order.user_id)
    bank = await db.get(MerchantBankAccount, order.bank_account_id) if order.bank_account_id else None
    traces = (
        await db.execute(
            select(PaymentTraceEvent)
            .where(PaymentTraceEvent.paj_order_id == order.id)
            .order_by(PaymentTraceEvent.created_at.desc())
        )
    ).scalars().all()
    webhooks = (
        await db.execute(
            select(PajWebhookEvent)
            .where(
                (PajWebhookEvent.local_order_id == order.id)
                | (PajWebhookEvent.paj_order_id == order.paj_order_id)
            )
            .order_by(PajWebhookEvent.received_at.desc())
        )
    ).scalars().all()
    api_logs = (
        await db.execute(
            select(ProviderApiLog)
            .where(ProviderApiLog.paj_order_id == order.id)
            .order_by(ProviderApiLog.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    refunds = (
        await db.execute(
            select(Refund)
            .where(Refund.paj_order_id == order.id)
            .order_by(Refund.created_at.desc())
        )
    ).scalars().all()

    return {
        "order": {
            **format_paj_offramp(order, is_owner=True),
            "merchantAddress": merchant.address if merchant else None,
        },
        "bankAccount": format_bank_account(bank, is_owner=True) if bank else None,
        "traces": [_format_trace_event(t) for t in traces],
        "webhooks": [_format_paj_webhook(w) for w in webhooks],
        "apiLogs": [_format_provider_log(a) for a in api_logs],
        "refunds": [serialize_refund(r) for r in refunds],
    }


@router.post("/paj/orders/{order_id}/reconcile")
async def admin_reconcile_paj_order(
    order_id: str,
    http_req: Request,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(order_id)
    order = await db.get(PajOfframpOrder, uuid_id)
    if not order:
        raise HTTPException(status_code=404, detail="paj_offramp_not_found")
    prior_status = order.status
    try:
        updated = await PajCashService().reconcile_offramp_order(db, order)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PajCashError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
            detail=exc.message,
        ) from exc

    await mark_intent_funded_from_paj(db, updated)
    await record_admin_audit(
        db,
        action="paj_order_reconcile",
        resource_type="paj_offramp_order",
        resource_id=str(updated.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        before={"status": prior_status},
        after={"status": updated.status, "txSignature": updated.tx_signature},
        commit=True,
    )
    return await get_admin_paj_order_detail(order_id, db=db)


@router.post("/paj/orders/{order_id}/scan-deposit")
async def admin_scan_paj_order_deposit(
    order_id: str,
    http_req: Request,
    applyIfMatched: bool = Query(default=False),
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    """Scan the Paj order deposit address (and bank-linked Solana address) on-chain."""
    if applyIfMatched and admin.role not in (AdminRole.OPS_ADMIN.value, AdminRole.SUPER_ADMIN.value):
        raise HTTPException(status_code=403, detail="Only ops_admin or super_admin can apply scanned deposits.")

    uuid_id = parse_uuid(order_id)
    order = await db.get(PajOfframpOrder, uuid_id)
    if not order:
        raise HTTPException(status_code=404, detail="paj_offramp_not_found")

    expected_atomic = _paj_expected_atomic(order)
    if not expected_atomic:
        raise HTTPException(status_code=400, detail="Offramp order has no token_amount.")

    bank = await db.get(MerchantBankAccount, order.bank_account_id) if order.bank_account_id else None
    intent = await db.get(PaymentIntent, order.payment_intent_id) if order.payment_intent_id else None

    addresses_to_scan = [order.deposit_address]
    if bank and bank.solana_address and bank.solana_address not in addresses_to_scan:
        addresses_to_scan.append(bank.solana_address)

    candidates: list[dict[str, Any]] = []
    matched_sig: str | None = None
    matched_addr: str | None = None

    async with AsyncClient(settings.SOLANA_RPC_URL) as client:
        seen_sigs: set[str] = set()
        for addr in addresses_to_scan:
            try:
                pubkeys = _query_pubkeys_for_transfer(addr, order.mint)
            except Exception:
                continue
            for pk in pubkeys:
                try:
                    sig_resp = await client.get_signatures_for_address(pk, limit=10)
                    for entry in sig_resp.value or []:
                        sig_str = str(entry.signature)
                        if sig_str in seen_sigs or getattr(entry, "err", None) is not None:
                            continue
                        seen_sigs.add(sig_str)
                        is_match = await verify_transfer(
                            sig_str,
                            order.mint,
                            addr,
                            expected_atomic,
                            order.created_at,
                            expected_memo=None,
                            before=None,
                        )
                        candidates.append({
                            "signature": sig_str,
                            "address": addr,
                            "matchedAmountAndMint": is_match,
                        })
                        if is_match and matched_sig is None:
                            matched_sig = sig_str
                            matched_addr = addr
                except Exception:
                    continue

    applied = False
    if applyIfMatched and matched_sig:
        order.tx_signature = matched_sig
        if order.status == PajOrderStatus.INIT.value:
            order.status = PajOrderStatus.PROCESSING.value
        order.updated_at = utc_now()
        db.add(order)
        if intent and intent.status in ("created", "failed"):
            intent.status = "funded"
            intent.failure_reason = None
            intent.fund_signature = intent.fund_signature or matched_sig
            intent.paid_via = "paj"
            intent.updated_at = utc_now()
            db.add(intent)
        await record_trace_event(
            db,
            source="paj",
            event_type="paj_deposit_address_onchain_seen",
            summary=f"Admin scan matched Solana deposit {matched_sig[:12]}... at {matched_addr[:8]}...",
            status="ok",
            payment_intent_id=order.payment_intent_id,
            paj_order_id=order.id,
            bank_account_id=order.bank_account_id,
            actor_type="admin",
            actor_id=str(admin.id),
            details={"signature": matched_sig, "address": matched_addr, "applied": True},
        )
        await record_admin_audit(
            db,
            action="paj_scan_deposit_applied",
            resource_type="paj_offramp_order",
            resource_id=str(order.id),
            admin=admin,
            ip_address=_client_ip(http_req),
            after={"txSignature": matched_sig, "address": matched_addr},
        )
        await db.commit()
        applied = True

    return {
        "orderId": str(order.id),
        "expectedMint": order.mint,
        "expectedAtomic": expected_atomic,
        "scannedAddresses": addresses_to_scan,
        "candidates": candidates,
        "matchedSignature": matched_sig,
        "applied": applied,
    }


@router.get("/paj/bank-accounts")
async def list_admin_paj_bank_accounts(
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    accounts = (
        await db.execute(
            select(MerchantBankAccount)
            .order_by(MerchantBankAccount.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    user_ids = list({a.user_id for a in accounts})
    users = (
        await db.execute(select(User).where(User.id.in_(user_ids)))
    ).scalars().all() if user_ids else []
    user_by_id = {u.id: u for u in users}
    return {
        "total": len(accounts),
        "items": [
            {
                **format_bank_account(a, is_owner=True),
                "merchantAddress": user_by_id[a.user_id].address if a.user_id in user_by_id else None,
            }
            for a in accounts
        ],
    }


@router.get("/paj/webhooks")
async def list_admin_paj_webhooks(
    limit: int = Query(default=100, ge=1, le=300),
    onlyInvalid: bool = Query(default=False),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(PajWebhookEvent)
    if onlyInvalid:
        stmt = stmt.where((PajWebhookEvent.signature_valid == False) | (PajWebhookEvent.matched == False))  # noqa: E712
    stmt = stmt.order_by(PajWebhookEvent.received_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {"total": len(rows), "items": [_format_paj_webhook(r) for r in rows]}


@router.get("/provider-logs")
async def list_admin_provider_logs(
    provider: Literal["all", "pajcash", "fossapay"] = Query(default="all"),
    onlyErrors: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(ProviderApiLog)
    if provider != "all":
        stmt = stmt.where(ProviderApiLog.provider == provider)
    if onlyErrors:
        stmt = stmt.where(ProviderApiLog.success == False)  # noqa: E712
    stmt = stmt.order_by(ProviderApiLog.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {"total": len(rows), "items": [_format_provider_log(r) for r in rows]}


# ---------------------------------------------------------------------------
# Refunds Queue & Controls
# ---------------------------------------------------------------------------


async def _enrich_refunds_with_site_accounting(
    db: AsyncSession,
    refunds: list[Refund],
    *,
    include_live_balance: bool = True,
) -> tuple[list[dict[str, Any]], dict[UUID, dict[str, Any]]]:
    """Attach site context and refund affordability metrics to serialized admin refunds."""
    intent_ids = list({r.payment_intent_id for r in refunds if r.payment_intent_id is not None})
    intents = (
        await db.execute(select(PaymentIntent).where(PaymentIntent.id.in_(intent_ids)))
    ).scalars().all() if intent_ids else []
    intent_by_id = {i.id: i for i in intents}

    collection_ids = list({i.site_collection_id for i in intents if i.site_collection_id is not None})
    collections = (
        await db.execute(select(SiteCollection).where(SiteCollection.id.in_(collection_ids)))
    ).scalars().all() if collection_ids else []
    collection_by_id = {c.id: c for c in collections}

    effective_site_by_refund: dict[UUID, UUID] = {}
    collection_by_refund: dict[UUID, SiteCollection] = {}
    for r in refunds:
        col = None
        if r.payment_intent_id and r.payment_intent_id in intent_by_id:
            col_id = intent_by_id[r.payment_intent_id].site_collection_id
            if col_id and col_id in collection_by_id:
                col = collection_by_id[col_id]
                collection_by_refund[r.id] = col
        eff_site_id = r.site_id or (col.site_id if col else None)
        if eff_site_id is not None:
            effective_site_by_refund[r.id] = eff_site_id

    accounting_by_site: dict[UUID, dict[str, Any]] = {}
    for sid in set(effective_site_by_refund.values()):
        try:
            accounting_by_site[sid] = await compute_site_accounting(
                db,
                site_id=sid,
                include_live_balance=include_live_balance,
            )
        except HTTPException:
            continue

    items: list[dict[str, Any]] = []
    for r in refunds:
        payload = serialize_refund(r)
        sid = effective_site_by_refund.get(r.id)
        col = collection_by_refund.get(r.id)
        acct = accounting_by_site.get(sid) if sid else None
        if sid is not None and payload.get("siteId") is None:
            payload["siteId"] = str(sid)
        payload["siteName"] = acct["site"]["name"] if acct else None
        payload["siteSlug"] = acct["site"]["slug"] if acct else None
        payload["collectionName"] = col.name if col else None
        payload["siteAccounting"] = (
            assess_site_refund_affordability(
                acct,
                refund_amount_ngn=_dec(r.amount_ngn),
                refund_status=r.status,
                refund_rail=r.rail,
            )
            if acct is not None
            else None
        )
        items.append(payload)

    return items, accounting_by_site


@router.get("/refunds")
async def list_admin_refunds(
    status: Literal["all", "requested", "approved", "processing", "completed", "failed", "rejected"] = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(Refund)
    if status != "all":
        stmt = stmt.where(Refund.status == status)
    stmt = stmt.order_by(Refund.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    items, _ = await _enrich_refunds_with_site_accounting(db, list(rows), include_live_balance=True)
    return {"total": len(items), "items": items}


@router.get("/refunds/{refund_id}")
async def get_admin_refund_detail(
    refund_id: str,
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(refund_id)
    refund = await db.get(Refund, uuid_id)
    if not refund:
        raise HTTPException(status_code=404, detail="refund_not_found")
    traces = (
        await db.execute(
            select(PaymentTraceEvent)
            .where(PaymentTraceEvent.refund_id == refund.id)
            .order_by(PaymentTraceEvent.created_at.desc())
        )
    ).scalars().all()
    payout = await db.get(FiatPayment, refund.payout_fiat_payment_id) if refund.payout_fiat_payment_id else None
    enriched_items, accounting_by_site = await _enrich_refunds_with_site_accounting(
        db, [refund], include_live_balance=True
    )
    enriched_refund = enriched_items[0]
    full_site_accounting = (
        accounting_by_site.get(UUID(enriched_refund["siteId"]))
        if enriched_refund.get("siteId")
        else None
    )
    return {
        "refund": enriched_refund,
        "payout": format_fiat_payment(payout, is_owner=True) if payout else None,
        "traces": [_format_trace_event(t) for t in traces],
        "siteAccounting": full_site_accounting,
    }


@router.post("/refunds/bank-enquiry")
async def admin_refund_bank_enquiry(
    req: RefundBankEnquiryRequest,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
):
    service = FossaPayService()
    try:
        account = await service.verify_bank_account(
            bank_code=req.bankCode.strip(),
            account_number=req.accountNumber.strip(),
        )
    except FossaPayError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
            detail=exc.message,
        ) from exc

    fee_info = None
    if req.amountNgn is not None:
        try:
            fee_info = await service.calculate_transfer_fee(amount_ngn=req.amountNgn)
        except Exception:
            fee_info = None

    wallet_info = None
    try:
        wallet_info = await service.get_master_ngn_wallet()
    except Exception:
        wallet_info = None

    return {
        "account": account,
        "fee": fee_info,
        "masterWallet": wallet_info,
        "requiresDualApproval": (
            req.amountNgn is not None
            and req.amountNgn > settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN
        ),
        "dualApprovalThresholdNgn": settings.ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN,
    }


@router.post("/refunds", status_code=201)
async def admin_create_refund(
    req: CreateRefundRequest,
    http_req: Request,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    refund = await create_refund_request(
        db,
        admin=admin,
        payment_intent_id=req.paymentIntentId,
        fiat_payment_id=req.fiatPaymentId,
        paj_order_id=req.pajOrderId,
        rail=req.rail.value,
        reason_code=req.reasonCode.value,
        reason_note=req.reasonNote,
        amount_ngn=req.amountNgn,
        amount_atomic=req.amountAtomic,
        token_symbol=req.tokenSymbol,
        destination_bank_code=req.destinationBankCode,
        destination_bank_name=req.destinationBankName,
        destination_account_number=req.destinationAccountNumber,
        destination_account_name=req.destinationAccountName,
        destination_wallet_address=req.destinationWalletAddress,
        tx_signature=req.txSignature,
        external_reference=req.externalReference,
        ip_address=_client_ip(http_req),
    )

    if (
        req.autoExecute
        and not refund.requires_dual_approval
        and admin.role in (AdminRole.OPS_ADMIN.value, AdminRole.SUPER_ADMIN.value)
    ):
        refund = await execute_refund(
            db,
            refund=refund,
            admin=admin,
            tx_signature=req.txSignature,
            external_reference=req.externalReference,
            note=req.reasonNote,
            ip_address=_client_ip(http_req),
        )

    return serialize_refund(refund)


@router.post("/refunds/{refund_id}/approve")
async def admin_approve_refund(
    refund_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(refund_id)
    refund = await db.get(Refund, uuid_id)
    if not refund:
        raise HTTPException(status_code=404, detail="refund_not_found")
    updated = await approve_refund(
        db,
        refund=refund,
        admin=admin,
        note=body.note if body else None,
        ip_address=_client_ip(http_req),
    )
    return serialize_refund(updated)


@router.post("/refunds/{refund_id}/reject")
async def admin_reject_refund(
    refund_id: str,
    req: RejectRefundRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(refund_id)
    refund = await db.get(Refund, uuid_id)
    if not refund:
        raise HTTPException(status_code=404, detail="refund_not_found")
    updated = await reject_refund(
        db,
        refund=refund,
        admin=admin,
        reason=req.reason,
        ip_address=_client_ip(http_req),
    )
    return serialize_refund(updated)


@router.post("/refunds/{refund_id}/execute")
async def admin_execute_refund(
    refund_id: str,
    http_req: Request,
    body: Optional[ExecuteRefundRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(refund_id)
    refund = await db.get(Refund, uuid_id)
    if not refund:
        raise HTTPException(status_code=404, detail="refund_not_found")
    updated = await execute_refund(
        db,
        refund=refund,
        admin=admin,
        tx_signature=body.txSignature if body else None,
        external_reference=body.externalReference if body else None,
        note=body.note if body else None,
        ip_address=_client_ip(http_req),
    )
    return serialize_refund(updated)


@router.post("/refunds/{refund_id}/reconcile")
async def admin_reconcile_refund(
    refund_id: str,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(refund_id)
    refund = await db.get(Refund, uuid_id)
    if not refund:
        raise HTTPException(status_code=404, detail="refund_not_found")
    if refund.payout_fiat_payment_id is None:
        return serialize_refund(refund)
    payout = await db.get(FiatPayment, refund.payout_fiat_payment_id)
    if payout is None:
        return serialize_refund(refund)
    try:
        updated_payout = await FossaPayService().reconcile_payout(db, payout)
    except FossaPayError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
            detail=exc.message,
        ) from exc
    synced = await sync_refund_from_payout(db, updated_payout)
    return serialize_refund(synced or refund)


# ---------------------------------------------------------------------------
# Payroll, Unlinked Fiat, Merchants, Sites, Webhooks, WhatsApp
# ---------------------------------------------------------------------------


@router.get("/payroll")
async def list_admin_payroll(db: AsyncSession = Depends(get_session)):
    groups = (
        await db.execute(select(PayrollGroup).order_by(PayrollGroup.created_at.desc()))
    ).scalars().all()
    user_ids = list({g.user_id for g in groups})
    users = (
        await db.execute(select(User).where(User.id.in_(user_ids)))
    ).scalars().all() if user_ids else []
    user_by_id = {u.id: u for u in users}

    items = []
    for group in groups:
        try:
            recipients = json.loads(group.recipients_json or "[]")
        except Exception:
            recipients = []
        total_atomic = sum(int(r.get("amountAtomic") or 0) for r in recipients)
        total_ngn = sum(_dec(r.get("amountNgn")) for r in recipients)
        employer = user_by_id.get(group.user_id)
        items.append({
            "id": str(group.id),
            "employerAddress": employer.address if employer else None,
            "employerRef": group.employer_ref,
            "title": group.title,
            "token": group.token,
            "status": group.status,
            "recipientCount": len(recipients),
            "totalAmountNgn": format(total_ngn, "f"),
            "totalAmountToken": format((Decimal(total_atomic) / Decimal(10**9)).normalize(), "f") if total_atomic else "0",
            "vaultSignature": group.vault_signature,
            "releaseSignature": group.release_signature,
            "failureReason": group.failure_reason,
            "releaseAt": _utc_iso(group.release_at),
            "createdAt": _utc_iso(group.created_at),
        })
    return {"total": len(items), "items": items}


@router.get("/unlinked-fiat")
async def list_unlinked_fiat_payments(db: AsyncSession = Depends(get_session)):
    rows = (
        await db.execute(
            select(FiatPayment)
            .where(FiatPayment.payment_intent_id.is_(None))
            .order_by(FiatPayment.created_at.desc())
            .limit(100)
        )
    ).scalars().all()
    user_ids = list({r.user_id for r in rows})
    users = (
        await db.execute(select(User).where(User.id.in_(user_ids)))
    ).scalars().all() if user_ids else []
    user_by_id = {u.id: u for u in users}
    return {
        "total": len(rows),
        "items": [
            {
                **format_fiat_payment(row, is_owner=True),
                "userAddress": user_by_id[row.user_id].address if row.user_id in user_by_id else None,
            }
            for row in rows
        ],
    }


@router.get("/merchants")
async def list_admin_merchants(
    q: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    users = (
        await db.execute(select(User).order_by(User.created_at.desc()))
    ).scalars().all()
    links = (await db.execute(select(WhatsAppLink))).scalars().all()
    phone_by_user: dict[UUID, str] = {}
    for link in links:
        phone_by_user.setdefault(link.merchant_id, mask_phone(link.phone_e164))

    banks = (await db.execute(select(MerchantBankAccount))).scalars().all()
    banks_by_user: dict[UUID, list[MerchantBankAccount]] = {}
    for b in banks:
        banks_by_user.setdefault(b.user_id, []).append(b)

    intents = (await db.execute(select(PaymentIntent))).scalars().all()
    intent_count_by_user: dict[UUID, int] = {}
    for pi in intents:
        intent_count_by_user[pi.user_id] = intent_count_by_user.get(pi.user_id, 0) + 1

    needle = q.strip().lower() if q and q.strip() else None
    items: list[dict[str, Any]] = []
    for u in users:
        phone = phone_by_user.get(u.id)
        if needle:
            haystack = f"{u.id} {u.address} {u.email or ''} {phone or ''}".lower()
            if needle not in haystack:
                continue
        items.append({
            "id": str(u.id),
            "address": u.address,
            "email": u.email,
            "hasWallet": not u.address.startswith("whatsapp:"),
            "phoneMasked": phone,
            "defaultSettlementTarget": u.default_settlement_target,
            "isSuspended": bool(u.is_suspended),
            "suspendedReason": u.suspended_reason,
            "bankAccountCount": len(banks_by_user.get(u.id, [])),
            "intentCount": intent_count_by_user.get(u.id, 0),
            "createdAt": _utc_iso(u.created_at),
        })
    return {"total": len(items), "items": items[:limit]}


@router.patch("/merchants/{user_id}")
async def admin_update_merchant(
    user_id: str,
    req: UpdateMerchantEmailRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(user_id)
    merchant = await db.get(User, uuid_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    normalized_email = req.email.strip().lower() if req.email and req.email.strip() else None
    if normalized_email is not None:
        if "@" not in normalized_email or "." not in normalized_email.split("@")[-1]:
            raise HTTPException(status_code=422, detail="Enter a valid email address.")
        existing = (
            await db.execute(
                select(User).where(
                    User.email == normalized_email,
                    User.id != merchant.id,
                )
            )
        ).scalars().first()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Email is already assigned to another merchant.")

    before = {"email": merchant.email}
    merchant.email = normalized_email
    merchant.updated_at = utc_now()
    db.add(merchant)
    await record_admin_audit(
        db,
        action="merchant_email_updated",
        resource_type="user",
        resource_id=str(merchant.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        before=before,
        after={"email": merchant.email},
    )
    await db.commit()
    return {"id": str(merchant.id), "address": merchant.address, "email": merchant.email}


@router.post("/merchants/{user_id}/suspend")
async def admin_suspend_merchant(
    user_id: str,
    req: SuspendMerchantRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(user_id)
    merchant = await db.get(User, uuid_id)
    if not merchant:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    before = {"isSuspended": bool(merchant.is_suspended), "reason": merchant.suspended_reason}
    merchant.is_suspended = req.suspended
    merchant.suspended_reason = req.reason.strip() if (req.suspended and req.reason) else None
    merchant.updated_at = utc_now()
    db.add(merchant)
    await record_admin_audit(
        db,
        action="merchant_suspended" if req.suspended else "merchant_unsuspended",
        resource_type="user",
        resource_id=str(merchant.id),
        admin=admin,
        reason=req.reason,
        ip_address=_client_ip(http_req),
        before=before,
        after={"isSuspended": merchant.is_suspended, "reason": merchant.suspended_reason},
    )
    await db.commit()
    return {
        "id": str(merchant.id),
        "address": merchant.address,
        "isSuspended": merchant.is_suspended,
        "suspendedReason": merchant.suspended_reason,
    }


@router.get("/fiat/master-audit")
async def get_admin_master_wallet_audit(db: AsyncSession = Depends(get_session)):
    """Master-wallet inflows vs payouts vs per-merchant liability reconciliation."""
    return await compute_admin_master_wallet_audit(db)


@router.post("/fiat/settle-merchant/{user_id}")
async def admin_settle_merchant_pending(
    user_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    """Trigger batch disbursement of accumulated pending fiat collections for a merchant."""
    merchant = await db.get(User, parse_uuid(user_id))
    if not merchant:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    result = await settle_pending_fiat_intents_for_user(
        db,
        user=merchant,
        manual=True,
        include_procured=False,
        actor_address=admin.wallet_address,
        actor_type="admin",
        actor_id=str(admin.id),
    )
    await record_admin_audit(
        db,
        action="admin_settle_merchant_pending",
        resource_type="user",
        resource_id=str(merchant.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
        after=result,
    )
    await db.commit()
    return result


@router.get("/sites")
async def list_admin_sites(
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    sites = (
        await db.execute(select(Site).order_by(Site.created_at.desc()).limit(limit))
    ).scalars().all()
    owner_ids = list({s.owner_id for s in sites})
    owners = (
        await db.execute(select(User).where(User.id.in_(owner_ids)))
    ).scalars().all() if owner_ids else []
    owner_by_id = {u.id: u for u in owners}

    links = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.merchant_id.in_(owner_ids)))
    ).scalars().all() if owner_ids else []
    phone_by_owner: dict[UUID, str] = {}
    for link in links:
        phone_by_owner.setdefault(link.merchant_id, mask_phone(link.phone_e164))

    site_ids = [s.id for s in sites]
    collections = (
        await db.execute(select(SiteCollection).where(SiteCollection.site_id.in_(site_ids)))
    ).scalars().all() if site_ids else []
    col_by_site: dict[UUID, list[SiteCollection]] = {}
    for c in collections:
        col_by_site.setdefault(c.site_id, []).append(c)

    return {
        "total": len(sites),
        "items": [
            {
                "id": str(s.id),
                "name": s.name,
                "slug": s.slug,
                "status": s.status,
                "ownerId": str(s.owner_id),
                "ownerAddress": owner_by_id[s.owner_id].address if s.owner_id in owner_by_id else None,
                "ownerEmail": owner_by_id[s.owner_id].email if s.owner_id in owner_by_id else None,
                "ownerPhoneMasked": phone_by_owner.get(s.owner_id),
                "fossapaySetupStatus": s.fossapay_setup_status,
                "collectionCount": len(col_by_site.get(s.id, [])),
                "publishedAt": _utc_iso(s.published_at),
                "createdAt": _utc_iso(s.created_at),
            }
            for s in sites
        ],
    }


@router.post("/sites/{site_id}/reassign")
async def admin_reassign_site(
    site_id: str,
    req: ReassignSiteRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    """Transfer ownership of a Veil Site (and its collections) to another merchant account by email, ID, or wallet."""
    has_email = bool(req.ownerEmail and req.ownerEmail.strip())
    has_addr = bool(req.ownerAddress and req.ownerAddress.strip())
    if req.ownerId is None and not has_email and not has_addr:
        raise HTTPException(
            status_code=400,
            detail="Provide ownerId, ownerEmail, or ownerAddress for the new site owner.",
        )

    uuid_id = parse_uuid(site_id)
    site = await db.get(Site, uuid_id)
    if not site:
        raise HTTPException(status_code=404, detail="site_not_found")

    new_owner: User | None = None
    if req.ownerId is not None:
        new_owner = await db.get(User, req.ownerId)
        if new_owner is None:
            raise HTTPException(status_code=404, detail="new_owner_not_found")
    elif has_email or (has_addr and "@" in (req.ownerAddress or "")):
        lookup_email = (req.ownerEmail if has_email else req.ownerAddress or "").strip().lower()
        new_owner = (
            await db.execute(select(User).where(User.email == lookup_email))
        ).scalars().first()
        if new_owner is None:
            raise HTTPException(
                status_code=404,
                detail="No merchant account found with that email address.",
            )
    else:
        trimmed = (req.ownerAddress or "").strip()
        new_owner = (
            await db.execute(select(User).where(User.address == trimmed))
        ).scalars().first()
        if new_owner is None:
            try:
                Pubkey.from_string(trimmed)
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail="New owner wallet address is invalid and no existing merchant matches that identifier.",
                ) from exc
            new_owner = User(address=trimmed)
            db.add(new_owner)
            await db.flush()

    if new_owner.is_suspended:
        raise HTTPException(
            status_code=409,
            detail="Cannot reassign a site to a suspended merchant account.",
        )
    if new_owner.id == site.owner_id:
        raise HTTPException(
            status_code=409,
            detail="Site is already assigned to this owner.",
        )

    prior_owner = await db.get(User, site.owner_id)
    before = {
        "ownerId": str(site.owner_id),
        "ownerAddress": prior_owner.address if prior_owner else None,
        "ownerEmail": prior_owner.email if prior_owner else None,
    }

    site.owner_id = new_owner.id
    site.updated_at = utc_now()
    db.add(site)

    after = {
        "ownerId": str(new_owner.id),
        "ownerAddress": new_owner.address,
        "ownerEmail": new_owner.email,
    }
    await record_trace_event(
        db,
        source="admin",
        event_type="admin_site_reassigned",
        summary=(
            f"Admin reassigned site /{site.slug} from "
            f"{(prior_owner.email or prior_owner.address) if prior_owner else site.owner_id} "
            f"to {new_owner.email or new_owner.address}"
        ),
        status="info",
        site_id=site.id,
        actor_address=admin.wallet_address,
        actor_type="admin",
        actor_id=str(admin.id),
        details={
            **before,
            "newOwnerId": str(new_owner.id),
            "newOwnerAddress": new_owner.address,
            "newOwnerEmail": new_owner.email,
            "reason": req.reason,
        },
    )
    await record_admin_audit(
        db,
        action="site_reassigned",
        resource_type="site",
        resource_id=str(site.id),
        admin=admin,
        reason=req.reason,
        ip_address=_client_ip(http_req),
        before=before,
        after=after,
    )
    await db.commit()
    await db.refresh(site)

    new_owner_link = (
        await db.execute(
            select(WhatsAppLink)
            .where(WhatsAppLink.merchant_id == new_owner.id)
            .order_by(WhatsAppLink.linked_at.desc())
        )
    ).scalars().first()
    return {
        "id": str(site.id),
        "name": site.name,
        "slug": site.slug,
        "status": site.status,
        "ownerId": str(site.owner_id),
        "ownerAddress": new_owner.address,
        "ownerEmail": new_owner.email,
        "ownerPhoneMasked": mask_phone(new_owner_link.phone_e164) if new_owner_link else None,
        "fossapaySetupStatus": site.fossapay_setup_status,
        "previousOwnerId": before["ownerId"],
        "previousOwnerAddress": before["ownerAddress"],
        "previousOwnerEmail": before["ownerEmail"],
    }


class AdminCollectionFeeRequest(BaseModel):
    feeBearer: Literal["customer", "merchant"]
    reason: Optional[str] = Field(default=None, max_length=400)


@router.get("/sites/{site_id}/accounting")
async def admin_get_site_accounting(
    site_id: str,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_session),
):
    """Return full collection, payout, refund, and live FossaPay wallet accounting for a site."""
    return await compute_site_accounting(
        db,
        site_id=parse_uuid(site_id),
        include_live_balance=True,
    )


@router.get("/sites/{site_id}/collections")
async def admin_list_site_collections(
    site_id: str,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_session),
):
    site = await db.get(Site, parse_uuid(site_id))
    if not site:
        raise HTTPException(status_code=404, detail="site_not_found")
    rows = (
        await db.execute(
            select(SiteCollection)
            .where(SiteCollection.site_id == site.id)
            .order_by(SiteCollection.created_at.desc())
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(c.id),
                "siteId": str(c.site_id),
                "name": c.name,
                "slug": c.slug,
                "amountNgn": c.amount_ngn,
                "feeBearer": c.fee_bearer,
                "historicalTellerEnabled": c.historical_teller_enabled,
                "status": c.status,
            }
            for c in rows
        ]
    }


@router.patch("/sites/collections/{collection_id}/fee-bearer")
async def admin_update_collection_fee_bearer(
    collection_id: str,
    req: AdminCollectionFeeRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    """Platform-admin override for collection fee bearer (applies only to newly created checkouts)."""
    collection = await db.get(SiteCollection, parse_uuid(collection_id))
    if not collection:
        raise HTTPException(status_code=404, detail="collection_not_found")
    prior = collection.fee_bearer
    collection.fee_bearer = req.feeBearer
    collection.updated_at = utc_now()
    db.add(collection)
    await record_site_audit(
        db,
        site_id=collection.site_id,
        collection_id=collection.id,
        actor_type="platform_admin",
        actor_id=str(admin.id),
        action="collection_fee_bearer_updated",
        target_type="collection",
        target_id=str(collection.id),
        reason=req.reason,
        details={"before": prior, "after": req.feeBearer},
    )
    await record_admin_audit(
        db,
        action="collection_fee_bearer_updated",
        resource_type="site_collection",
        resource_id=str(collection.id),
        admin=admin,
        reason=req.reason,
        ip_address=_client_ip(http_req),
        before={"feeBearer": prior},
        after={"feeBearer": req.feeBearer},
    )
    await db.commit()
    return {
        "id": str(collection.id),
        "siteId": str(collection.site_id),
        "feeBearer": collection.fee_bearer,
        "historicalTellerEnabled": collection.historical_teller_enabled,
    }


@router.post("/sites/{site_id}/unpublish")
async def admin_unpublish_site(
    site_id: str,
    http_req: Request,
    body: Optional[AdminActionNoteRequest] = Body(default=None),
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(site_id)
    site = await db.get(Site, uuid_id)
    if not site:
        raise HTTPException(status_code=404, detail="site_not_found")
    before = {"status": site.status}
    site.status = "draft"
    site.updated_at = utc_now()
    db.add(site)
    await record_trace_event(
        db,
        source="admin",
        event_type="admin_site_unpublished",
        summary=f"Admin unpublished site /{site.slug}",
        status="warn",
        site_id=site.id,
        actor_type="admin",
        actor_id=str(admin.id),
        details={"note": body.note if body else None},
    )
    await record_admin_audit(
        db,
        action="site_unpublished",
        resource_type="site",
        resource_id=str(site.id),
        admin=admin,
        reason=body.note if body else None,
        ip_address=_client_ip(http_req),
        before=before,
        after={"status": site.status},
    )
    await db.commit()
    return {"id": str(site.id), "slug": site.slug, "status": site.status}


@router.get("/webhooks")
async def list_admin_webhooks(
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
):
    fp_rows = (
        await db.execute(
            select(FossaPayWebhookEvent)
            .order_by(FossaPayWebhookEvent.received_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    paj_rows = (
        await db.execute(
            select(PajWebhookEvent)
            .order_by(PajWebhookEvent.received_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "fossapay": [
            {
                "eventId": w.event_id,
                "eventType": w.event_type,
                "reference": w.reference,
                "receivedAt": _utc_iso(w.received_at),
            }
            for w in fp_rows
        ],
        "pajcash": [_format_paj_webhook(w) for w in paj_rows],
    }


@router.get("/whatsapp/outbound")
async def list_admin_whatsapp_outbound(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(WhatsAppOutboundMessage)
    if status and status != "all":
        stmt = stmt.where(WhatsAppOutboundMessage.status == status)
    stmt = stmt.order_by(WhatsAppOutboundMessage.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": str(r.id),
                "recipientPhone": mask_phone(r.recipient_phone),
                "messageType": r.message_type,
                "providerMessageId": r.provider_message_id,
                "status": r.status,
                "errorJson": r.error_json,
                "createdAt": _utc_iso(r.created_at),
                "updatedAt": _utc_iso(r.updated_at),
            }
            for r in rows
        ],
    }


@router.post("/whatsapp/outbound/{msg_id}/retry")
async def retry_admin_whatsapp_outbound(
    msg_id: str,
    http_req: Request,
    admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(msg_id)
    row = await db.get(WhatsAppOutboundMessage, uuid_id)
    if not row:
        raise HTTPException(status_code=404, detail="whatsapp_outbound_not_found")
    try:
        payload = json.loads(row.payload_json or "{}")
    except Exception:
        payload = {}
    text = payload.get("body") or payload.get("text")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=400, detail="Outbound message payload cannot be retried automatically.")

    await send_whatsapp(row.recipient_phone, text)
    await record_admin_audit(
        db,
        action="whatsapp_outbound_retried",
        resource_type="whatsapp_outbound_message",
        resource_id=str(row.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        commit=True,
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Admin Team, Sessions & Global Audit Logs
# ---------------------------------------------------------------------------


@router.get("/team")
async def list_admin_team(db: AsyncSession = Depends(get_session)):
    admins = (
        await db.execute(select(AdminUser).order_by(AdminUser.created_at.asc()))
    ).scalars().all()
    return {"items": [serialize_admin_user(a) for a in admins]}


@router.post("/team", status_code=201)
async def create_team_admin(
    req: CreateTeamAdminRequest,
    http_req: Request,
    admin: AdminUser = Depends(_SUPER_ONLY),
    db: AsyncSession = Depends(get_session),
):
    if not req.email and not req.walletAddress:
        raise HTTPException(status_code=400, detail="Provide an email or walletAddress.")
    try:
        target = await create_or_update_admin_user(
            db,
            email=req.email,
            password=req.password,
            full_name=req.fullName,
            wallet_address=req.walletAddress,
            role=req.role.value,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await record_admin_audit(
        db,
        action="admin_team_created",
        resource_type="admin_user",
        resource_id=str(target.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        after=serialize_admin_user(target),
        commit=True,
    )
    return serialize_admin_user(target)


@router.patch("/team/{admin_id}")
async def update_team_admin(
    admin_id: str,
    req: UpdateTeamAdminRequest,
    http_req: Request,
    admin: AdminUser = Depends(_SUPER_ONLY),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(admin_id)
    target = await db.get(AdminUser, uuid_id)
    if not target:
        raise HTTPException(status_code=404, detail="admin_not_found")
    if target.id == admin.id and req.isActive is False:
        raise HTTPException(status_code=409, detail="You cannot disable your own active admin account.")

    before = serialize_admin_user(target)
    if req.role is not None:
        target.role = req.role.value
    if req.isActive is not None:
        target.is_active = req.isActive
        if not req.isActive:
            active_sessions = (
                await db.execute(
                    select(AdminSession).where(
                        AdminSession.admin_user_id == target.id,
                        AdminSession.revoked_at.is_(None),
                    )
                )
            ).scalars().all()
            now = utc_now()
            for sess in active_sessions:
                sess.revoked_at = now
                db.add(sess)
    if req.fullName is not None:
        target.full_name = req.fullName.strip() or None
    if req.resetTotp:
        target.totp_enabled = False
        target.totp_secret_encrypted = None

    target.updated_at = utc_now()
    db.add(target)
    await record_admin_audit(
        db,
        action="admin_team_updated",
        resource_type="admin_user",
        resource_id=str(target.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        before=before,
        after=serialize_admin_user(target),
    )
    await db.commit()
    await db.refresh(target)
    return serialize_admin_user(target)


@router.delete("/team/{admin_id}")
async def deactivate_team_admin(
    admin_id: str,
    http_req: Request,
    admin: AdminUser = Depends(_SUPER_ONLY),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(admin_id)
    target = await db.get(AdminUser, uuid_id)
    if not target:
        raise HTTPException(status_code=404, detail="admin_not_found")
    if target.id == admin.id:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own active admin session.")

    before = serialize_admin_user(target)
    target.is_active = False
    target.updated_at = utc_now()
    db.add(target)

    sessions = (
        await db.execute(
            select(AdminSession).where(
                AdminSession.admin_user_id == target.id,
                AdminSession.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = utc_now()
    for sess in sessions:
        sess.revoked_at = now
        db.add(sess)

    await record_admin_audit(
        db,
        action="admin_team_deactivated",
        resource_type="admin_user",
        resource_id=str(target.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        before=before,
        after=serialize_admin_user(target),
        status="warn",
    )
    await db.commit()
    await db.refresh(target)
    return serialize_admin_user(target)


@router.get("/sessions")
async def list_admin_sessions(
    admin: AdminUser = Depends(_SUPER_ONLY),
    db: AsyncSession = Depends(get_session),
):
    rows = (
        await db.execute(
            select(AdminSession).order_by(AdminSession.created_at.desc()).limit(100)
        )
    ).scalars().all()
    admin_ids = list({r.admin_user_id for r in rows})
    admins = (
        await db.execute(select(AdminUser).where(AdminUser.id.in_(admin_ids)))
    ).scalars().all() if admin_ids else []
    admin_by_id = {a.id: a for a in admins}
    return {
        "items": [
            {
                "id": str(s.id),
                "adminUserId": str(s.admin_user_id),
                "adminEmail": admin_by_id[s.admin_user_id].email if s.admin_user_id in admin_by_id else None,
                "adminWallet": admin_by_id[s.admin_user_id].wallet_address if s.admin_user_id in admin_by_id else None,
                "authMethod": s.auth_method,
                "setupOnly": bool(s.setup_only),
                "ipAddress": s.ip_address,
                "userAgent": s.user_agent,
                "expiresAt": _utc_iso(s.expires_at),
                "revokedAt": _utc_iso(s.revoked_at),
                "createdAt": _utc_iso(s.created_at),
            }
            for s in rows
        ]
    }


@router.delete("/sessions/{session_id}")
async def revoke_admin_session_by_id(
    session_id: str,
    http_req: Request,
    admin: AdminUser = Depends(_SUPER_ONLY),
    db: AsyncSession = Depends(get_session),
):
    uuid_id = parse_uuid(session_id)
    session = await db.get(AdminSession, uuid_id)
    if not session:
        raise HTTPException(status_code=404, detail="session_not_found")
    if session.revoked_at is None:
        session.revoked_at = utc_now()
        db.add(session)
        await record_admin_audit(
            db,
            action="admin_session_revoked",
            resource_type="admin_session",
            resource_id=str(session.id),
            admin=admin,
            ip_address=_client_ip(http_req),
            status="warn",
        )
        await db.commit()
    return {"ok": True}


@router.get("/audit-logs")
async def list_admin_audit_logs(
    action: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_session),
):
    stmt = select(AdminAuditLog)
    if action and action != "all":
        stmt = stmt.where(AdminAuditLog.action == action)
    stmt = stmt.order_by(AdminAuditLog.created_at.desc()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "total": len(rows),
        "items": [
            {
                "id": str(r.id),
                "adminUserId": str(r.admin_user_id) if r.admin_user_id else None,
                "adminEmail": r.admin_email,
                "adminRole": r.admin_role,
                "action": r.action,
                "resourceType": r.resource_type,
                "resourceId": r.resource_id,
                "reason": r.reason,
                "requestId": r.request_id,
                "ipAddress": r.ip_address,
                "before": json.loads(r.before_json) if r.before_json else None,
                "after": json.loads(r.after_json) if r.after_json else None,
                "status": r.status,
                "createdAt": _utc_iso(r.created_at),
            }
            for r in rows
        ],
    }


class AdminBroadcastRequest(BaseModel):
    audience_type: Literal["all", "selected", "single", "site_subscribers"]
    channel_mode: Literal["user_preference", "whatsapp", "email", "both"] = "user_preference"
    subject: Optional[str] = Field(default=None, max_length=160)
    body: str = Field(min_length=1, max_length=3000)
    user_ids: list[str] = Field(default_factory=list, max_length=500)
    site_id: Optional[str] = None

    @field_validator("body")
    @classmethod
    def _clean_body(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message body cannot be blank.")
        return trimmed


class AdminBroadcastPreviewRequest(BaseModel):
    audience_type: Literal["all", "selected", "single", "site_subscribers"]
    channel_mode: Literal["user_preference", "whatsapp", "email", "both"] = "user_preference"
    user_ids: list[str] = Field(default_factory=list, max_length=500)
    site_id: Optional[str] = None


async def _resolve_broadcast_targets(
    db: AsyncSession,
    *,
    audience_type: str,
    channel_mode: str,
    user_ids: list[str],
    site_id: str | None,
) -> dict[str, Any]:
    """Resolve deduplicated WhatsApp phone and email targets for an admin broadcast."""
    resolved_site: Site | None = None
    recipient_records: list[dict[str, Any]] = []
    parsed_user_ids: list[UUID] = []

    if audience_type == "site_subscribers":
        if not site_id:
            raise HTTPException(status_code=422, detail="site_id is required for site_subscribers audience")
        site_uuid = parse_uuid(site_id)
        resolved_site = await db.get(Site, site_uuid)
        if resolved_site is None:
            raise HTTPException(status_code=404, detail="site_not_found")
        subs = (
            await db.execute(
                select(SiteSubscription).where(
                    SiteSubscription.site_id == resolved_site.id,
                    SiteSubscription.is_active == True,  # noqa: E712
                )
            )
        ).scalars().all()
        sub_user_ids = [s.user_id for s in subs if s.user_id is not None]
        users_by_id: dict[UUID, User] = {}
        phones_by_user: dict[UUID, str] = {}
        if sub_user_ids:
            users = (await db.execute(select(User).where(User.id.in_(sub_user_ids)))).scalars().all()
            users_by_id = {u.id: u for u in users}
            links = (
                await db.execute(select(WhatsAppLink).where(WhatsAppLink.merchant_id.in_(sub_user_ids)))
            ).scalars().all()
            phones_by_user = {lnk.merchant_id: lnk.phone_e164 for lnk in links}
        for sub in subs:
            user = users_by_id.get(sub.user_id) if sub.user_id else None
            pref = effective_notification_channel(user) if user else (sub.channel or "whatsapp")
            phone = sub.phone_e164 or (phones_by_user.get(user.id) if user else None)
            email = (sub.email or (user.email if user else None) or "").strip().lower() or None
            recipient_records.append({"pref": pref, "phone": phone, "email": email})
    else:
        if audience_type == "all":
            users = (
                await db.execute(select(User).where(User.is_suspended == False))  # noqa: E712
            ).scalars().all()
        elif audience_type == "single":
            if len(user_ids) != 1:
                raise HTTPException(status_code=422, detail="Provide exactly one user_id for single audience")
            uid = parse_uuid(user_ids[0])
            user = await db.get(User, uid)
            if user is None:
                raise HTTPException(status_code=404, detail="user_not_found")
            users = [user]
            parsed_user_ids = [uid]
        else:  # selected
            if not user_ids:
                raise HTTPException(status_code=422, detail="Select at least one user for selected audience")
            parsed_user_ids = list(dict.fromkeys(parse_uuid(uid) for uid in user_ids))
            users = (
                await db.execute(select(User).where(User.id.in_(parsed_user_ids)))
            ).scalars().all()

        uids = [u.id for u in users]
        phones_by_user = {}
        if uids:
            links = (
                await db.execute(select(WhatsAppLink).where(WhatsAppLink.merchant_id.in_(uids)))
            ).scalars().all()
            phones_by_user = {lnk.merchant_id: lnk.phone_e164 for lnk in links}

        for u in users:
            recipient_records.append(
                {
                    "pref": effective_notification_channel(u),
                    "phone": phones_by_user.get(u.id),
                    "email": (u.email or "").strip().lower() or None,
                }
            )

    wa_targets: list[str] = []
    wa_seen: set[str] = set()
    email_targets: list[str] = []
    email_seen: set[str] = set()
    unreachable = 0

    for rec in recipient_records:
        effective_mode = rec["pref"] if channel_mode == "user_preference" else channel_mode
        wants_wa = effective_mode in {"whatsapp", "both"}
        wants_email = effective_mode in {"email", "both"}
        reachable = False
        if wants_wa and rec["phone"]:
            reachable = True
            if rec["phone"] not in wa_seen:
                wa_seen.add(rec["phone"])
                wa_targets.append(rec["phone"])
        if wants_email and rec["email"]:
            reachable = True
            if rec["email"] not in email_seen:
                email_seen.add(rec["email"])
                email_targets.append(rec["email"])
        if not reachable:
            unreachable += 1

    return {
        "site": resolved_site,
        "parsed_user_ids": [str(u) for u in parsed_user_ids],
        "total_recipients": len(recipient_records),
        "wa_targets": wa_targets,
        "email_targets": email_targets,
        "unreachable": unreachable,
    }


def _serialize_broadcast(row: AdminBroadcast) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "adminUserId": str(row.admin_user_id),
        "adminEmail": row.admin_email,
        "audienceType": row.audience_type,
        "channelMode": row.channel_mode,
        "subject": row.subject,
        "body": row.body,
        "targetSiteId": str(row.target_site_id) if row.target_site_id else None,
        "targetUserIds": json.loads(row.target_user_ids_json) if row.target_user_ids_json else [],
        "totalRecipients": row.total_recipients,
        "whatsappSent": row.whatsapp_sent,
        "emailSent": row.email_sent,
        "failedCount": row.failed_count,
        "status": row.status,
        "createdAt": _utc_iso(row.created_at),
    }


@router.post("/broadcasts/preview")
async def preview_admin_broadcast(
    payload: AdminBroadcastPreviewRequest,
    _admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    resolved = await _resolve_broadcast_targets(
        db,
        audience_type=payload.audience_type,
        channel_mode=payload.channel_mode,
        user_ids=payload.user_ids,
        site_id=payload.site_id,
    )
    return {
        "audienceType": payload.audience_type,
        "channelMode": payload.channel_mode,
        "totalRecipients": resolved["total_recipients"],
        "whatsappTargets": len(resolved["wa_targets"]),
        "emailTargets": len(resolved["email_targets"]),
        "unreachableCount": resolved["unreachable"],
        "whatsappConfigured": bool(settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID),
        "emailConfigured": is_email_configured(),
        "siteName": resolved["site"].name if resolved["site"] else None,
    }


@router.post("/broadcasts")
async def send_admin_broadcast(
    payload: AdminBroadcastRequest,
    http_req: Request,
    admin: AdminUser = Depends(_OPS_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    resolved = await _resolve_broadcast_targets(
        db,
        audience_type=payload.audience_type,
        channel_mode=payload.channel_mode,
        user_ids=payload.user_ids,
        site_id=payload.site_id,
    )
    wa_targets: list[str] = resolved["wa_targets"]
    email_targets: list[str] = resolved["email_targets"]
    resolved_site: Site | None = resolved["site"]

    subject = (payload.subject or "").strip() or (
        f"Update from {resolved_site.name}" if resolved_site else "Announcement from Veil"
    )
    wa_body = f"*{subject}*\n\n{payload.body}" if payload.subject and payload.subject.strip() else payload.body

    wa_sent = 0
    email_sent = 0
    failed = 0

    for phone in wa_targets:
        try:
            await send_whatsapp(phone, wa_body)
            wa_sent += 1
        except Exception:
            failed += 1

    for addr in email_targets:
        try:
            await send_email(addr, subject=subject, text_body=payload.body)
            email_sent += 1
        except (EmailNotConfiguredError, EmailDeliveryError, Exception):
            failed += 1

    total_attempted = len(wa_targets) + len(email_targets)
    if total_attempted == 0:
        status_val = "no_reachable_recipients"
    elif failed == 0:
        status_val = "sent"
    elif wa_sent + email_sent > 0:
        status_val = "partial"
    else:
        status_val = "failed"

    broadcast = AdminBroadcast(
        admin_user_id=admin.id,
        admin_email=admin.email,
        audience_type=payload.audience_type,
        channel_mode=payload.channel_mode,
        subject=subject,
        body=payload.body,
        target_user_ids_json=json.dumps(resolved["parsed_user_ids"]) if resolved["parsed_user_ids"] else None,
        target_site_id=resolved_site.id if resolved_site else None,
        total_recipients=resolved["total_recipients"],
        whatsapp_sent=wa_sent,
        email_sent=email_sent,
        failed_count=failed,
        status=status_val,
    )
    db.add(broadcast)
    await db.flush()
    await record_admin_audit(
        db,
        action="admin_broadcast_sent",
        resource_type="admin_broadcast",
        resource_id=str(broadcast.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        after={
            "audienceType": payload.audience_type,
            "channelMode": payload.channel_mode,
            "totalRecipients": resolved["total_recipients"],
            "whatsappSent": wa_sent,
            "emailSent": email_sent,
            "failedCount": failed,
            "status": status_val,
        },
        status="ok" if failed == 0 else "warn",
    )
    await db.commit()
    await db.refresh(broadcast)
    return _serialize_broadcast(broadcast)


@router.get("/broadcasts")
async def list_admin_broadcasts(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: AdminUser = Depends(_SUPPORT_OR_ABOVE),
    db: AsyncSession = Depends(get_session),
):
    rows = (
        await db.execute(
            select(AdminBroadcast)
            .order_by(AdminBroadcast.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "total": len(rows),
        "items": [_serialize_broadcast(row) for row in rows],
    }
