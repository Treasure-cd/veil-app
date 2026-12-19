from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import Refund, RefundStatus
from app.models.payment import FiatPayment, PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.services import site_collections as collection_service

EXCEL_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_value(value: Any) -> Any:
    """Prevent CSV/Excel formula injection while preserving numeric and null types."""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    if text and text.lstrip().startswith(EXCEL_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _derive_online_status(
    intent: PaymentIntent | None,
    has_completed_refund: bool,
) -> str:
    if has_completed_refund:
        return "refunded"
    if intent is None:
        return "pending"
    if intent.status in {"funded", "claimed"}:
        return "paid"
    if intent.status == "failed":
        if intent.failure_reason == "cancelled":
            return "cancelled"
        if intent.failure_reason == "expired":
            return "expired"
        return "failed"
    return "pending"


def _derive_historical_status(teller: HistoricalTellerSubmission) -> str:
    if teller.status in {"verified", "receipt_issued"}:
        return "historical_approved"
    if teller.status == "rejected":
        return "rejected"
    return "historical_review"


@dataclass
class CollectionReportData:
    summary: dict[str, Any]
    collections: list[SiteCollection]
    rows: list[dict[str, Any]]
    total_filtered: int


async def query_site_collection_report(
    db: AsyncSession,
    *,
    site: Site,
    collection_id: UUID | None = None,
    status_filter: str | None = None,
    route_filter: str | None = None,
    include_refunded: bool = True,
    start_dt: datetime | None = None,
    end_dt: datetime | None = None,
    search_q: str | None = None,
    page: int = 1,
    page_size: int = 25,
    paginate: bool = True,
) -> CollectionReportData:
    """Build authoritative site collection report rows & totals (OCR never counted as payment)."""
    collections = await collection_service.list_site_collections(db, site)
    if collection_id is not None:
        collections = [c for c in collections if c.id == collection_id]

    collection_map = {c.id: c for c in collections}
    if not collection_map:
        return CollectionReportData(
            summary={
                "paid_online_count": 0,
                "paid_online_ngn": "0",
                "pending_count": 0,
                "failed_or_cancelled_count": 0,
                "refunded_count": 0,
                "refunded_ngn": "0",
                "historical_review_count": 0,
                "historical_approved_count": 0,
                "historical_approved_ngn": "0",
                "historical_rejected_count": 0,
                "total_records": 0,
                "highest_collection_name": None,
                "highest_collection_ngn": "0",
            },
            collections=[],
            rows=[],
            total_filtered=0,
        )

    cids = list(collection_map.keys())
    sub_query = (
        select(SiteCollectionSubmission, PaymentIntent)
        .outerjoin(PaymentIntent, PaymentIntent.id == SiteCollectionSubmission.payment_intent_id)
        .where(SiteCollectionSubmission.collection_id.in_(cids))
    )
    if start_dt:
        sub_query = sub_query.where(SiteCollectionSubmission.created_at >= start_dt)
    if end_dt:
        sub_query = sub_query.where(SiteCollectionSubmission.created_at < end_dt)
    sub_rows = (await db.execute(sub_query)).all()

    intent_ids = [intent.id for _, intent in sub_rows if intent is not None]
    fiat_by_intent: dict[UUID, FiatPayment] = {}
    refund_intents: set[UUID] = set()
    latest_refund_by_intent: dict[UUID, Refund] = {}
    completed_refund_by_intent: dict[UUID, Refund] = {}
    receipt_by_intent: dict[UUID, SiteCollectionReceipt] = {}
    if intent_ids:
        fiat_rows = (
            await db.execute(
                select(FiatPayment)
                .where(
                    FiatPayment.payment_intent_id.in_(intent_ids),
                    FiatPayment.flow == "checkout",
                )
                .order_by(FiatPayment.created_at.desc())
            )
        ).scalars().all()
        for fp in fiat_rows:
            if fp.payment_intent_id and fp.payment_intent_id not in fiat_by_intent:
                fiat_by_intent[fp.payment_intent_id] = fp

        refund_rows = (
            await db.execute(
                select(Refund)
                .where(
                    Refund.payment_intent_id.in_(intent_ids),
                    Refund.status.notin_(
                        (RefundStatus.REJECTED.value, RefundStatus.FAILED.value)
                    ),
                )
                .order_by(Refund.created_at.desc())
            )
        ).scalars().all()
        for ref in refund_rows:
            if ref.payment_intent_id is None:
                continue
            if ref.payment_intent_id not in latest_refund_by_intent:
                latest_refund_by_intent[ref.payment_intent_id] = ref
            if ref.status == RefundStatus.COMPLETED.value:
                refund_intents.add(ref.payment_intent_id)
                if ref.payment_intent_id not in completed_refund_by_intent:
                    completed_refund_by_intent[ref.payment_intent_id] = ref

        receipt_rows = (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.payment_intent_id.in_(intent_ids)
                )
            )
        ).scalars().all()
        receipt_by_intent = {
            r.payment_intent_id: r for r in receipt_rows if r.payment_intent_id is not None
        }

    hist_query = select(HistoricalTellerSubmission).where(
        HistoricalTellerSubmission.collection_id.in_(cids)
    )
    if start_dt:
        hist_query = hist_query.where(HistoricalTellerSubmission.created_at >= start_dt)
    if end_dt:
        hist_query = hist_query.where(HistoricalTellerSubmission.created_at < end_dt)
    hist_rows = (await db.execute(hist_query)).scalars().all()

    hist_ids = [h.id for h in hist_rows]
    receipt_by_hist: dict[UUID, SiteCollectionReceipt] = {}
    if hist_ids:
        hist_receipts = (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.historical_submission_id.in_(hist_ids)
                )
            )
        ).scalars().all()
        receipt_by_hist = {
            r.historical_submission_id: r
            for r in hist_receipts
            if r.historical_submission_id is not None
        }

    records: list[dict[str, Any]] = []

    paid_online_count = 0
    paid_online_ngn = Decimal("0")
    pending_count = 0
    failed_count = 0
    refunded_count = 0
    refunded_ngn = Decimal("0")
    hist_review_count = 0
    hist_approved_count = 0
    hist_approved_ngn = Decimal("0")
    hist_rejected_count = 0
    collection_totals: dict[UUID, Decimal] = {cid: Decimal("0") for cid in cids}

    for sub, intent in sub_rows:
        collection = collection_map[sub.collection_id]
        has_refund = bool(intent and intent.id in refund_intents)
        norm_status = _derive_online_status(intent, has_refund)
        fiat = fiat_by_intent.get(intent.id) if intent else None
        receipt = receipt_by_intent.get(intent.id) if intent else None
        active_refund = (
            completed_refund_by_intent.get(intent.id)
            or latest_refund_by_intent.get(intent.id)
            if intent
            else None
        )
        route = (intent.paid_via if intent and intent.paid_via else ("fossapay" if fiat else (sub.source or "web")))
        amount_int = int(Decimal(intent.amount_ngn or collection.amount_ngn)) if intent else collection.amount_ngn

        if norm_status == "paid":
            paid_online_count += 1
            paid_online_ngn += Decimal(amount_int)
            collection_totals[collection.id] += Decimal(amount_int)
        elif norm_status == "pending":
            pending_count += 1
        elif norm_status == "refunded":
            refunded_count += 1
            refunded_ngn += Decimal(
                active_refund.amount_ngn
                if active_refund and active_refund.amount_ngn
                else str(amount_int)
            )
        else:
            failed_count += 1

        records.append(
            {
                "id": str(sub.id),
                "record_type": "online_checkout",
                "collection_id": str(collection.id),
                "collection_name": collection.name,
                "collection_slug": collection.slug,
                "status": norm_status,
                "raw_status": intent.status if intent else "not_created",
                "route": route,
                "source": sub.source,
                "amount_ngn": amount_int,
                "currency": "NGN",
                "fee_bearer": sub.fee_bearer or (fiat.fee_bearer if fiat else None) or collection.fee_bearer,
                "fee_ngn": fiat.fee if fiat else None,
                "amount_payable_ngn": fiat.amount_payable if fiat else None,
                "settlement_amount_ngn": fiat.settlement_amount if fiat else None,
                "payer_name": sub.payer_name,
                "payer_email": sub.payer_email,
                "payer_reference": None,
                "payment_intent_id": str(intent.id) if intent else None,
                "receipt_id": str(receipt.id) if receipt else None,
                "receipt_number": receipt.receipt_number if receipt else None,
                "receipt_status": receipt.status if receipt else None,
                "refund_id": str(active_refund.id) if active_refund else None,
                "refund_status": active_refund.status if active_refund else None,
                "refund_rail": active_refund.rail if active_refund else None,
                "refund_amount_ngn": active_refund.amount_ngn if active_refund else None,
                "refund_reason_code": active_refund.reason_code if active_refund else None,
                "refund_reason_note": active_refund.reason_note if active_refund else None,
                "refund_reference": (
                    (active_refund.tx_signature or active_refund.external_reference)
                    if active_refund
                    else None
                ),
                "refunded_at": (
                    (active_refund.completed_at or active_refund.created_at)
                    if active_refund
                    else None
                ),
                "responses": sub.response_data or {},
                "submitted_at": sub.created_at,
                "paid_at": (fiat.completed_at or intent.updated_at) if norm_status in {"paid", "refunded"} and intent else None,
            }
        )

    for h in hist_rows:
        collection = collection_map[h.collection_id]
        norm_status = _derive_historical_status(h)
        receipt = receipt_by_hist.get(h.id)
        amount_int = h.claimed_amount_ngn or collection.amount_ngn

        if norm_status == "historical_approved":
            hist_approved_count += 1
            hist_approved_ngn += Decimal(amount_int)
            collection_totals[collection.id] += Decimal(amount_int)
        elif norm_status == "rejected":
            hist_rejected_count += 1
        else:
            hist_review_count += 1

        records.append(
            {
                "id": str(h.id),
                "record_type": "historical_teller",
                "collection_id": str(collection.id),
                "collection_name": collection.name,
                "collection_slug": collection.slug,
                "status": norm_status,
                "raw_status": h.status,
                "route": "historical_teller",
                "source": "historical_teller",
                "amount_ngn": amount_int,
                "currency": "NGN",
                "fee_bearer": None,
                "fee_ngn": None,
                "amount_payable_ngn": None,
                "settlement_amount_ngn": None,
                "payer_name": h.payer_name,
                "payer_email": h.payer_email,
                "payer_reference": h.payer_reference or h.claimed_reference,
                "payment_intent_id": None,
                "receipt_id": str(receipt.id) if receipt else None,
                "receipt_number": receipt.receipt_number if receipt else None,
                "receipt_status": receipt.status if receipt else None,
                "refund_id": None,
                "refund_status": None,
                "refund_rail": None,
                "refund_amount_ngn": None,
                "refund_reason_code": None,
                "refund_reason_note": None,
                "refund_reference": None,
                "refunded_at": None,
                "responses": h.response_data or {},
                "submitted_at": h.created_at,
                "paid_at": h.claimed_paid_at or h.reviewed_at,
                "ocr_status": h.ocr_status,
                "review_reason": h.review_reason,
            }
        )

    # Apply requested UI filters cleanly.
    filtered = records
    if status_filter and status_filter != "all":
        sf = status_filter.strip().lower()
        if sf == "failed_cancelled":
            filtered = [r for r in filtered if r["status"] in {"failed", "cancelled", "expired"}]
        else:
            filtered = [r for r in filtered if r["status"] == sf]
    elif not include_refunded:
        filtered = [r for r in filtered if r["status"] != "refunded"]

    if route_filter and route_filter != "all":
        rf = route_filter.strip().lower()
        filtered = [r for r in filtered if (r["route"] or "").lower() == rf]

    if search_q and search_q.strip():
        needle = search_q.strip().lower()
        filtered = [
            r
            for r in filtered
            if needle in " ".join(
                str(v or "")
                for v in (
                    r.get("collection_name"),
                    r.get("payer_name"),
                    r.get("payer_email"),
                    r.get("payer_reference"),
                    r.get("receipt_number"),
                    r.get("payment_intent_id"),
                    *list((r.get("responses") or {}).values()),
                )
            ).lower()
        ]

    filtered.sort(key=lambda r: r["submitted_at"], reverse=True)
    total_filtered = len(filtered)
    if paginate:
        offset = max(0, (page - 1) * page_size)
        paged_rows = filtered[offset : offset + page_size]
    else:
        paged_rows = filtered

    return CollectionReportData(
        summary={
            "paid_online_count": paid_online_count,
            "paid_online_ngn": str(paid_online_ngn),
            "pending_count": pending_count,
            "failed_or_cancelled_count": failed_count,
            "refunded_count": refunded_count,
            "refunded_ngn": str(refunded_ngn),
            "historical_review_count": hist_review_count,
            "historical_approved_count": hist_approved_count,
            "historical_approved_ngn": str(hist_approved_ngn),
            "historical_rejected_count": hist_rejected_count,
            "total_records": len(records),
            "highest_collection_name": (
                collection_map[max(collection_totals, key=collection_totals.get)].name
                if any(collection_totals.values()) else None
            ),
            "highest_collection_ngn": str(max(collection_totals.values(), default=Decimal("0"))),
        },
        collections=collections,
        rows=paged_rows,
        total_filtered=total_filtered,
    )


def build_collections_xlsx_workbook(
    *,
    site: Site,
    report: CollectionReportData,
    include_refunded: bool = True,
) -> bytes:
    """Generate a formatted, formula-safe real Excel workbook honoring active filters."""
    wb = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")

    # Sheet 1: Summary
    ws_summary = wb.active
    ws_summary.title = "Summary"
    summary_rows = [
        ["Site", sanitize_excel_value(site.name)],
        ["Paid Online Count", report.summary["paid_online_count"]],
        ["Paid Online Total (NGN)", int(Decimal(report.summary["paid_online_ngn"]))],
        ["Pending Online Count", report.summary["pending_count"]],
        ["Failed / Cancelled Count", report.summary["failed_or_cancelled_count"]],
        ["Refunded Count", report.summary["refunded_count"]],
        ["Refunded Total (NGN)", int(Decimal(report.summary.get("refunded_ngn", "0")))],
        ["Refunded Records Included", "Yes" if include_refunded else "No"],
        ["Historical Pending Review", report.summary["historical_review_count"]],
        ["Historical Approved Count", report.summary["historical_approved_count"]],
        ["Historical Approved Total (NGN)", int(Decimal(report.summary["historical_approved_ngn"]))],
        ["Historical Rejected Count", report.summary["historical_rejected_count"]],
        ["Highest Collection", sanitize_excel_value(report.summary.get("highest_collection_name"))],
        ["Highest Collection Total (NGN)", int(Decimal(report.summary.get("highest_collection_ngn", "0")))],
        ["Filtered Records Exported", report.total_filtered],
    ]
    ws_summary.append(["Metric", "Value"])
    for r in summary_rows:
        ws_summary.append(r)
    for cell in ws_summary[1]:
        cell.font = header_font
        cell.fill = header_fill
    ws_summary.column_dimensions["A"].width = 34
    ws_summary.column_dimensions["B"].width = 28

    # Sheet 2: Detailed Records (adds custom form columns ONLY when relevant collections define fields)
    ws_records = wb.create_sheet(title="Records")
    form_field_defs: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for collection in report.collections:
        for f in collection.form_fields:
            fid = str(f.get("id") or "")
            label = str(f.get("label") or fid)
            if fid and fid not in seen_ids:
                seen_ids.add(fid)
                form_field_defs.append((fid, label))

    base_headers = [
        "Record ID",
        "Record Type",
        "Collection ID",
        "Collection Name",
        "Submitted At (UTC)",
        "Paid At (UTC)",
        "Status",
        "Raw Status",
        "Route",
        "Amount",
        "Currency",
        "Fee Bearer",
        "Fee",
        "Settlement Amount",
        "Payer Name",
        "Payer Email",
        "Payer Reference",
        "Receipt Number",
        "Receipt Status",
        "Refund Status",
        "Refunded Amount (NGN)",
        "Refund Reason",
        "Refund Reference",
        "Refunded At (UTC)",
    ]
    headers = base_headers + [sanitize_excel_value(label) for _, label in form_field_defs]
    ws_records.append(headers)
    for cell in ws_records[1]:
        cell.font = header_font
        cell.fill = header_fill
    ws_records.freeze_panes = "A2"

    for r in report.rows:
        submitted_at = (
            r["submitted_at"].strftime("%Y-%m-%d %H:%M:%S")
            if isinstance(r["submitted_at"], datetime)
            else str(r["submitted_at"] or "")
        )
        paid_at = (
            r["paid_at"].strftime("%Y-%m-%d %H:%M:%S")
            if isinstance(r.get("paid_at"), datetime)
            else ""
        )
        refunded_at = (
            r["refunded_at"].strftime("%Y-%m-%d %H:%M:%S")
            if isinstance(r.get("refunded_at"), datetime)
            else ""
        )
        refund_reason = (
            f"{r.get('refund_reason_code')}: {r.get('refund_reason_note')}"
            if r.get("refund_reason_code") and r.get("refund_reason_note")
            else (r.get("refund_reason_note") or r.get("refund_reason_code") or "")
        )
        row_values: list[Any] = [
            sanitize_excel_value(r["id"]),
            sanitize_excel_value(r["record_type"]),
            sanitize_excel_value(r["collection_id"]),
            sanitize_excel_value(r["collection_name"]),
            submitted_at,
            paid_at,
            sanitize_excel_value(r["status"]),
            sanitize_excel_value(r["raw_status"]),
            sanitize_excel_value(r["route"]),
            int(r["amount_ngn"]),
            "NGN",
            sanitize_excel_value(r["fee_bearer"] or ""),
            sanitize_excel_value(r["fee_ngn"] or ""),
            sanitize_excel_value(r["settlement_amount_ngn"] or ""),
            sanitize_excel_value(r["payer_name"] or ""),
            sanitize_excel_value(r["payer_email"] or ""),
            sanitize_excel_value(r["payer_reference"] or ""),
            sanitize_excel_value(r["receipt_number"] or ""),
            sanitize_excel_value(r["receipt_status"] or ""),
            sanitize_excel_value(r.get("refund_status") or ""),
            sanitize_excel_value(r.get("refund_amount_ngn") or ""),
            sanitize_excel_value(refund_reason),
            sanitize_excel_value(r.get("refund_reference") or ""),
            refunded_at,
        ]
        answers = r.get("responses") or {}
        for fid, _ in form_field_defs:
            val = answers.get(fid, "")
            if isinstance(val, bool):
                row_values.append("Yes" if val else "No")
            else:
                row_values.append(sanitize_excel_value(val))
        ws_records.append(row_values)

    for row_idx in range(2, len(report.rows) + 2):
        ws_records.cell(row=row_idx, column=10).number_format = "#,##0"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def list_payer_collection_history(
    db: AsyncSession,
    *,
    user: User,
) -> dict[str, Any]:
    """Return strictly the signed-in payer's own submissions, tellers, and receipts."""
    linked_phones = list(
        (
            await db.execute(
                select(WhatsAppLink.phone_e164).where(WhatsAppLink.merchant_id == user.id)
            )
        ).scalars().all()
    )

    sub_filters = [SiteCollectionSubmission.user_id == user.id]
    if user.email:
        sub_filters.append(SiteCollectionSubmission.payer_email == user.email.lower())
    if linked_phones:
        sub_filters.append(SiteCollectionSubmission.payer_phone_e164.in_(linked_phones))

    sub_rows = (
        await db.execute(
            select(SiteCollectionSubmission, SiteCollection, Site, PaymentIntent)
            .join(SiteCollection, SiteCollection.id == SiteCollectionSubmission.collection_id)
            .join(Site, Site.id == SiteCollection.site_id)
            .outerjoin(PaymentIntent, PaymentIntent.id == SiteCollectionSubmission.payment_intent_id)
            .where(or_(*sub_filters))
            .order_by(SiteCollectionSubmission.created_at.desc())
        )
    ).all()

    hist_filters = [HistoricalTellerSubmission.submitted_by_user_id == user.id]
    if user.email:
        hist_filters.append(HistoricalTellerSubmission.payer_email == user.email.lower())
    if linked_phones:
        hist_filters.append(HistoricalTellerSubmission.payer_phone_e164.in_(linked_phones))

    hist_rows = (
        await db.execute(
            select(HistoricalTellerSubmission, SiteCollection, Site)
            .join(SiteCollection, SiteCollection.id == HistoricalTellerSubmission.collection_id)
            .join(Site, Site.id == SiteCollection.site_id)
            .where(or_(*hist_filters))
            .order_by(HistoricalTellerSubmission.created_at.desc())
        )
    ).all()

    intent_ids = [intent.id for _, _, _, intent in sub_rows if intent is not None]
    hist_ids = [h.id for h, _, _ in hist_rows]
    receipts_by_intent: dict[UUID, SiteCollectionReceipt] = {}
    receipts_by_hist: dict[UUID, SiteCollectionReceipt] = {}
    refunded_intent_ids: set[UUID] = set()
    if intent_ids:
        for r in (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.payment_intent_id.in_(intent_ids)
                )
            )
        ).scalars().all():
            if r.payment_intent_id:
                receipts_by_intent[r.payment_intent_id] = r
        for row in (
            await db.execute(
                select(Refund.payment_intent_id).where(
                    Refund.payment_intent_id.in_(intent_ids),
                    Refund.status == RefundStatus.COMPLETED.value,
                )
            )
        ).all():
            if row[0] is not None:
                refunded_intent_ids.add(row[0])
    if hist_ids:
        for r in (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.historical_submission_id.in_(hist_ids)
                )
            )
        ).scalars().all():
            if r.historical_submission_id:
                receipts_by_hist[r.historical_submission_id] = r

    items: list[dict[str, Any]] = []
    for sub, collection, site, intent in sub_rows:
        receipt = receipts_by_intent.get(intent.id) if intent else None
        norm = _derive_online_status(intent, bool(intent and intent.id in refunded_intent_ids))
        if norm == "paid":
            next_action = {"type": "download_receipt", "label": "View Receipt"} if receipt else None
        elif norm == "refunded":
            next_action = None
        elif norm == "pending" and intent is not None:
            next_action = {"type": "pay", "label": "Complete Payment", "href": f"/pay/{intent.id}"}
        else:
            next_action = {
                "type": "restart",
                "label": "Start New Checkout",
                "href": f"/{site.slug}/collections/{collection.slug}",
            }

        items.append(
            {
                "id": str(sub.id),
                "kind": "online_checkout",
                "site_id": str(site.id),
                "site_name": site.name,
                "site_slug": site.slug,
                "collection_id": str(collection.id),
                "collection_name": collection.name,
                "collection_slug": collection.slug,
                "amount_ngn": int(Decimal(intent.amount_ngn or collection.amount_ngn)) if intent else collection.amount_ngn,
                "status": norm,
                "status_label": {
                    "paid": "Online payment confirmed",
                    "refunded": "Payment refunded",
                    "pending": "Awaiting payment",
                    "cancelled": "Payment cancelled",
                    "expired": "Payment window expired",
                    "failed": "Payment failed",
                }.get(norm, norm),
                "receipt_id": str(receipt.id) if receipt else None,
                "receipt_number": receipt.receipt_number if receipt else None,
                "receipt_status": receipt.status if receipt else None,
                "next_action": next_action,
                "created_at": sub.created_at,
            }
        )

    for h, collection, site in hist_rows:
        receipt = receipts_by_hist.get(h.id)
        can_resubmit = (
            collection.historical_teller_enabled
            and h.status in {"rejected", "resubmission_required"}
        )
        items.append(
            {
                "id": str(h.id),
                "kind": "historical_teller",
                "site_id": str(site.id),
                "site_name": site.name,
                "site_slug": site.slug,
                "collection_id": str(collection.id),
                "collection_name": collection.name,
                "collection_slug": collection.slug,
                "amount_ngn": h.claimed_amount_ngn or collection.amount_ngn,
                "status": h.status,
                "status_label": {
                    "submitted": "Historical teller submitted (pending review)",
                    "processing": "Historical teller screening (pending review)",
                    "pending_review": "Historical teller under review",
                    "verified": "Historical teller approved",
                    "receipt_issued": "Historical receipt issued",
                    "rejected": "Historical teller rejected",
                    "resubmission_required": "Historical teller needs resubmission",
                }.get(h.status, h.status),
                "review_reason": h.review_reason,
                "receipt_id": str(receipt.id) if receipt else None,
                "receipt_number": receipt.receipt_number if receipt else None,
                "receipt_status": receipt.status if receipt else None,
                "next_action": (
                    {"type": "download_receipt", "label": "Download Historical Receipt"}
                    if receipt
                    else (
                        {
                            "type": "resubmit",
                            "label": "Upload Corrected Teller",
                            "href": f"/{site.slug}/collections/{collection.slug}?resubmit={h.id}",
                        }
                        if can_resubmit
                        else None
                    )
                ),
                "created_at": h.created_at,
            }
        )

    items.sort(key=lambda i: i["created_at"], reverse=True)
    return {"items": items}
