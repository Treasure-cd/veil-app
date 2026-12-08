import html
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
from typing import Any
from uuid import UUID, uuid4

import nh3
from fastapi import HTTPException
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
    SiteReceiptTemplate,
)
from app.models.user import User
from app.services.site_memberships import record_site_audit

ALLOWED_PLACEHOLDERS = frozenset(
    {
        "site_name",
        "collection_name",
        "receipt_number",
        "amount",
        "amount_ngn",
        "currency",
        "paid_at",
        "payment_route",
        "payer_name",
        "payer_reference",
        "payer_email",
        "student_name",
        "student_id",
        "issued_at",
    }
)

PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
FORBIDDEN_TEMPLATE_PATTERNS = (
    re.compile(r"<\s*(script|iframe|object|embed|link|meta|form|style|svg|img)\b", re.IGNORECASE),
    re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"data\s*:", re.IGNORECASE),
    re.compile(r"@import\b", re.IGNORECASE),
    re.compile(r"url\s*\(", re.IGNORECASE),
    re.compile(r"expression\s*\(", re.IGNORECASE),
)

ALLOWED_HTML_TAGS = {
    "div",
    "section",
    "header",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "p",
    "span",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "br",
    "hr",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "ul",
    "ol",
    "li",
}
ALLOWED_CSS_PROPS = frozenset(
    {
        "color",
        "background-color",
        "font-size",
        "font-weight",
        "font-family",
        "text-align",
        "padding",
        "margin",
        "margin-top",
        "margin-bottom",
        "border",
        "border-top",
        "border-bottom",
        "border-radius",
    }
)
SAFE_CSS_VALUE_RE = re.compile(r"^[#a-zA-Z0-9\s.,%()/-]{1,80}$")

DEFAULT_RECEIPT_TEMPLATE = """<section style="font-family: sans-serif; padding: 24px; border: 1px solid #e5e7eb; border-radius: 12px;">
  <header style="border-bottom: 1px solid #e5e7eb; padding-bottom: 12px; margin-bottom: 16px;">
    <h1 style="font-size: 20px; margin: 0;">{{site_name}} Official Receipt</h1>
    <p style="font-size: 13px; color: #52525b; margin-top: 4px;">Receipt #{{receipt_number}}</p>
  </header>
  <table style="width: 100%; border-collapse: collapse;">
    <tbody>
      <tr><td style="padding: 6px 0; color: #52525b;">Collection</td><td style="padding: 6px 0; text-align: right;"><strong>{{collection_name}}</strong></td></tr>
      <tr><td style="padding: 6px 0; color: #52525b;">Payer</td><td style="padding: 6px 0; text-align: right;">{{payer_name}}</td></tr>
      <tr><td style="padding: 6px 0; color: #52525b;">Reference</td><td style="padding: 6px 0; text-align: right;">{{payer_reference}}</td></tr>
      <tr><td style="padding: 6px 0; color: #52525b;">Amount Paid</td><td style="padding: 6px 0; text-align: right;"><strong>{{amount}}</strong></td></tr>
      <tr><td style="padding: 6px 0; color: #52525b;">Payment Route</td><td style="padding: 6px 0; text-align: right;">{{payment_route}}</td></tr>
      <tr><td style="padding: 6px 0; color: #52525b;">Paid On</td><td style="padding: 6px 0; text-align: right;">{{paid_at}}</td></tr>
    </tbody>
  </table>
  <footer style="margin-top: 16px; padding-top: 12px; border-top: 1px solid #e5e7eb; font-size: 12px; color: #71717a;">
    Issued on {{issued_at}} via Veil
  </footer>
</section>"""


def _sanitize_style_attr(raw_style: str) -> str:
    kept: list[str] = []
    for declaration in raw_style.split(";"):
        if ":" not in declaration:
            continue
        prop, val = declaration.split(":", 1)
        prop_name = prop.strip().lower()
        prop_val = val.strip()
        if (
            prop_name in ALLOWED_CSS_PROPS
            and SAFE_CSS_VALUE_RE.fullmatch(prop_val)
            and "url(" not in prop_val.lower()
            and "expression(" not in prop_val.lower()
        ):
            kept.append(f"{prop_name}: {prop_val}")
    return "; ".join(kept)


class _StyleScrubberParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        clean_attrs = []
        for k, v in attrs:
            if k == "style" and v:
                safe_style = _sanitize_style_attr(v)
                if safe_style:
                    clean_attrs.append(f'style="{html.escape(safe_style, quote=True)}"')
        attr_str = (" " + " ".join(clean_attrs)) if clean_attrs else ""
        self.parts.append(f"<{tag}{attr_str}>")

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&#{name};")


def validate_and_sanitize_receipt_template(raw_html: str) -> str:
    """Validate placeholders and sanitize HTML/CSS cleanly without executing JS."""
    text = (raw_html or "").strip()
    if not text or len(text) > 32 * 1024:
        raise HTTPException(
            status_code=422,
            detail="Receipt template must be between 1 and 32,768 characters.",
        )

    for pattern in FORBIDDEN_TEMPLATE_PATTERNS:
        if pattern.search(text):
            raise HTTPException(
                status_code=422,
                detail="Receipt templates cannot include scripts, event handlers, embedded frames, external resources, or CSS URLs.",
            )

    found_placeholders = {m.group(1) for m in PLACEHOLDER_PATTERN.finditer(text)}
    unknown = found_placeholders - ALLOWED_PLACEHOLDERS
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported template placeholder(s): {', '.join(sorted(unknown))}",
        )

    cleaned = nh3.clean(
        text,
        tags=ALLOWED_HTML_TAGS,
        attributes={"*": {"style"}},
        url_schemes=set(),
        link_rel=None,
        strip_comments=True,
    )
    scrubber = _StyleScrubberParser()
    scrubber.feed(cleaned)
    scrubber.close()
    sanitized = "".join(scrubber.parts).strip()
    if not sanitized:
        raise HTTPException(status_code=422, detail="Receipt template produced empty markup.")
    return sanitized


def render_receipt_html(template_html: str, values: dict[str, str]) -> str:
    """Substitute escaped verified values into a pre-sanitized template."""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in ALLOWED_PLACEHOLDERS:
            return ""
        return html.escape(values.get(key, "—") or "—", quote=True)

    return PLACEHOLDER_PATTERN.sub(_replace, template_html)


def _html_to_plain_lines(rendered_html: str) -> list[str]:
    text = re.sub(r"<(?:/?(?:h[1-4]|p|tr|li|div|section|header|footer|br)\b[^>]*)>", "\n", rendered_html)
    text = re.sub(r"</td\s*>\s*<td\b[^>]*>", " : ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return [line for line in lines if line]


def render_receipt_pdf(receipt: SiteCollectionReceipt, site: Site, collection: SiteCollection) -> bytes:
    """Render a downloadable official PDF receipt in pure Python via ReportLab."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 24 * mm

    pdf.setTitle(f"Receipt {receipt.receipt_number}")
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(20 * mm, y, f"{site.name} — Payment Receipt")
    y -= 8 * mm

    pdf.setFont("Helvetica", 10)
    pdf.drawString(20 * mm, y, f"Receipt Number: {receipt.receipt_number}")
    y -= 5 * mm
    status_label = "REVOKED" if receipt.status == "revoked" else "OFFICIAL RECEIPT"
    pdf.drawString(20 * mm, y, f"Status: {status_label}")
    y -= 8 * mm
    pdf.line(20 * mm, y, width - 20 * mm, y)
    y -= 8 * mm

    lines = _html_to_plain_lines(receipt.rendered_html)
    for idx, line in enumerate(lines[:36]):
        if idx == 0 and site.name.lower() in line.lower() and "receipt" in line.lower():
            continue
        if y < 25 * mm:
            pdf.showPage()
            y = height - 24 * mm
        pdf.setFont("Helvetica", 10)
        pdf.drawString(20 * mm, y, line[:105])
        y -= 6 * mm

    if receipt.status == "revoked":
        y -= 4 * mm
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(20 * mm, y, f"REVOKED: {receipt.revoked_reason or 'Revoked by administrator'}")

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


async def resolve_effective_template(
    db: AsyncSession, site_id: UUID, collection_id: UUID
) -> SiteReceiptTemplate | None:
    """Prefer approved collection-specific template, falling back to site default template."""
    collection_tpl = (
        await db.execute(
            select(SiteReceiptTemplate)
            .where(
                SiteReceiptTemplate.site_id == site_id,
                SiteReceiptTemplate.collection_id == collection_id,
                SiteReceiptTemplate.status == "approved",
            )
            .order_by(SiteReceiptTemplate.approved_at.desc(), SiteReceiptTemplate.updated_at.desc())
            .limit(1)
        )
    ).scalars().first()
    if collection_tpl is not None:
        return collection_tpl

    return (
        await db.execute(
            select(SiteReceiptTemplate)
            .where(
                SiteReceiptTemplate.site_id == site_id,
                SiteReceiptTemplate.collection_id.is_(None),
                SiteReceiptTemplate.status == "approved",
            )
            .order_by(SiteReceiptTemplate.approved_at.desc(), SiteReceiptTemplate.updated_at.desc())
            .limit(1)
        )
    ).scalars().first()


def _extract_payer_fields(
    response_data: dict[str, Any] | None,
    *,
    explicit_name: str | None = None,
    explicit_email: str | None = None,
    explicit_ref: str | None = None,
) -> tuple[str, str, str]:
    data = response_data or {}
    name = explicit_name or ""
    email = explicit_email or ""
    ref = explicit_ref or ""
    for key in ("full_name", "student_name", "name", "payer_name"):
        if not name and isinstance(data.get(key), str) and data[key].strip():
            name = data[key].strip()
    for key in ("email", "payer_email", "student_email"):
        if not email and isinstance(data.get(key), str) and data[key].strip():
            email = data[key].strip()
    for key in ("student_id", "matric_no", "reg_no", "reference", "payer_reference"):
        if not ref and isinstance(data.get(key), str) and data[key].strip():
            ref = data[key].strip()
    return name or email or "Verified Payer", email or "—", ref or "—"


def _receipt_number(site_slug: str, paid_at: datetime) -> str:
    prefix = re.sub(r"[^A-Z0-9]", "", site_slug.upper())[:6] or "VEIL"
    return f"RCP-{prefix}-{paid_at:%Y%m%d}-{uuid4().hex[:6].upper()}"


async def issue_receipt_for_paid_intent(
    db: AsyncSession,
    intent: PaymentIntent,
) -> SiteCollectionReceipt | None:
    """Idempotently issue a receipt ONLY when intent belongs to a collection and is confirmed paid."""
    if intent.site_collection_id is None or intent.status not in {"funded", "claimed"}:
        return None

    existing = (
        await db.execute(
            select(SiteCollectionReceipt).where(
                SiteCollectionReceipt.payment_intent_id == intent.id
            )
        )
    ).scalars().first()
    if existing is not None:
        return existing

    collection = await db.get(SiteCollection, intent.site_collection_id)
    if collection is None:
        return None
    site = await db.get(Site, collection.site_id)
    if site is None:
        return None

    submission = (
        await db.execute(
            select(SiteCollectionSubmission).where(
                SiteCollectionSubmission.payment_intent_id == intent.id
            )
        )
    ).scalars().first()

    template = await resolve_effective_template(db, site.id, collection.id)
    tpl_html = template.html_template if template else DEFAULT_RECEIPT_TEMPLATE
    paid_at = intent.updated_at or utc_now()
    issued_at = utc_now()
    receipt_num = _receipt_number(site.slug, paid_at)
    payer_name, payer_email, payer_ref = _extract_payer_fields(
        submission.response_data if submission else None,
        explicit_name=submission.payer_name if submission else None,
        explicit_email=submission.payer_email if submission else None,
        explicit_ref=submission.payer_reference if hasattr(submission, "payer_reference") else None,
    )
    amount_int = int(float(intent.amount_ngn or collection.amount_ngn))
    route_label = {
        "fossapay": "FossaPay Bank Transfer",
        "paj": "Paj Cash",
        "crypto": "Solana On-Chain",
    }.get(intent.paid_via or "", "Verified Online Payment")

    values = {
        "site_name": site.name,
        "collection_name": collection.name,
        "receipt_number": receipt_num,
        "amount": f"NGN {amount_int:,}",
        "amount_ngn": str(amount_int),
        "currency": "NGN",
        "paid_at": f"{paid_at:%Y-%m-%d %H:%M UTC}",
        "payment_route": route_label,
        "payer_name": payer_name,
        "payer_reference": payer_ref if payer_ref != "—" else receipt_num,
        "payer_email": payer_email,
        "student_name": payer_name,
        "student_id": payer_ref,
        "issued_at": f"{issued_at:%Y-%m-%d %H:%M UTC}",
    }
    rendered = render_receipt_html(tpl_html, values)

    receipt = SiteCollectionReceipt(
        receipt_number=receipt_num,
        site_id=site.id,
        collection_id=collection.id,
        template_id=template.id if template else None,
        source_type="online_checkout",
        payment_intent_id=intent.id,
        payer_user_id=submission.user_id if submission else None,
        payer_name=payer_name,
        payer_reference=payer_ref if payer_ref != "—" else None,
        payer_email=submission.payer_email if submission else None,
        payer_phone_e164=submission.payer_phone_e164 if submission else None,
        amount_ngn=amount_int,
        paid_at=paid_at,
        rendered_html=rendered,
        issued_at=issued_at,
    )
    db.add(receipt)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        existing_retry = (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.payment_intent_id == intent.id
                )
            )
        ).scalars().first()
        return existing_retry

    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="system",
        actor_id=None,
        action="receipt_issued",
        target_type="site_collection_receipt",
        target_id=str(receipt.id),
        details={
            "receiptNumber": receipt.receipt_number,
            "sourceType": "online_checkout",
            "paymentIntentId": str(intent.id),
        },
    )
    await db.commit()
    await db.refresh(receipt)
    return receipt


async def issue_receipt_for_historical_teller(
    db: AsyncSession,
    *,
    teller: HistoricalTellerSubmission,
    reviewer: User,
) -> SiteCollectionReceipt:
    """Idempotently issue a receipt strictly AFTER human approval of a historical teller."""
    if teller.status not in {"verified", "receipt_issued"}:
        raise HTTPException(
            status_code=409,
            detail="A receipt can only be issued after human approval.",
        )

    existing = (
        await db.execute(
            select(SiteCollectionReceipt).where(
                SiteCollectionReceipt.historical_submission_id == teller.id
            )
        )
    ).scalars().first()
    if existing is not None:
        return existing

    site = await db.get(Site, teller.site_id)
    collection = await db.get(SiteCollection, teller.collection_id)
    if site is None or collection is None:
        raise HTTPException(status_code=404, detail="Collection not found.")

    template = await resolve_effective_template(db, site.id, collection.id)
    tpl_html = template.html_template if template else DEFAULT_RECEIPT_TEMPLATE
    paid_at = teller.claimed_paid_at or teller.created_at or utc_now()
    issued_at = utc_now()
    receipt_num = _receipt_number(site.slug, paid_at)
    payer_name, payer_email, payer_ref = _extract_payer_fields(
        teller.response_data,
        explicit_name=teller.payer_name,
        explicit_email=teller.payer_email,
        explicit_ref=teller.payer_reference or teller.claimed_reference,
    )
    amount_int = teller.claimed_amount_ngn or collection.amount_ngn
    values = {
        "site_name": site.name,
        "collection_name": collection.name,
        "receipt_number": receipt_num,
        "amount": f"NGN {amount_int:,}",
        "amount_ngn": str(amount_int),
        "currency": "NGN",
        "paid_at": f"{paid_at:%Y-%m-%d %H:%M UTC}",
        "payment_route": "Historical Teller (Verified)",
        "payer_name": payer_name,
        "payer_reference": payer_ref,
        "payer_email": payer_email,
        "student_name": payer_name,
        "student_id": payer_ref,
        "issued_at": f"{issued_at:%Y-%m-%d %H:%M UTC}",
    }
    rendered = render_receipt_html(tpl_html, values)

    receipt = SiteCollectionReceipt(
        receipt_number=receipt_num,
        site_id=site.id,
        collection_id=collection.id,
        template_id=template.id if template else None,
        source_type="historical_teller",
        historical_submission_id=teller.id,
        payer_user_id=teller.submitted_by_user_id,
        payer_name=payer_name,
        payer_reference=teller.payer_reference or teller.claimed_reference,
        payer_email=teller.payer_email,
        payer_phone_e164=teller.payer_phone_e164,
        amount_ngn=amount_int,
        paid_at=paid_at,
        rendered_html=rendered,
        issued_by_user_id=reviewer.id,
        issued_at=issued_at,
    )
    db.add(receipt)
    await db.flush()
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user",
        actor_id=str(reviewer.id),
        action="receipt_issued",
        target_type="site_collection_receipt",
        target_id=str(receipt.id),
        details={
            "receiptNumber": receipt.receipt_number,
            "sourceType": "historical_teller",
            "historicalSubmissionId": str(teller.id),
        },
    )
    return receipt


async def revoke_receipt(
    db: AsyncSession,
    *,
    receipt: SiteCollectionReceipt,
    actor: User,
    reason: str,
) -> SiteCollectionReceipt:
    clean_reason = reason.strip()
    if not clean_reason:
        raise HTTPException(status_code=422, detail="Provide a reason for revoking this receipt.")
    if receipt.status == "revoked":
        return receipt

    now = utc_now()
    receipt.status = "revoked"
    receipt.revoked_by_user_id = actor.id
    receipt.revoked_at = now
    receipt.revoked_reason = clean_reason[:500]
    receipt.updated_at = now
    db.add(receipt)
    await record_site_audit(
        db,
        site_id=receipt.site_id,
        collection_id=receipt.collection_id,
        actor_type="user",
        actor_id=str(actor.id),
        action="receipt_revoked",
        target_type="site_collection_receipt",
        target_id=str(receipt.id),
        reason=clean_reason,
        details={"receiptNumber": receipt.receipt_number},
    )
    await db.commit()
    await db.refresh(receipt)
    return receipt
