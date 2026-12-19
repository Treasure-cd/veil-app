import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from fastapi import HTTPException
from loguru import logger
from solders.pubkey import Pubkey
from sqlalchemy import desc, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import FiatPayment, PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
    SiteMembership,
)
from app.models.user import User, utc_now
from app.models.whatsapp import WhatsAppLink, WhatsAppSession
from app.services import site_collections as collection_service
from app.services.notifications import (
    VALID_NOTIFICATION_CHANNELS,
    deliver_notification,
    effective_notification_channel,
    is_subscribed_to_site,
    list_user_subscriptions,
    subscribe_to_site,
    unsubscribe_from_site,
)
from app.services.payment import FossaPayError, FossaPayService
from app.services.payment_intents import create_payment_intent
from app.services.site_memberships import list_manageable_sites
from app.services.whatsapp_client import buttons, format_ngn, list_message, send_whatsapp
from app.services.whatsapp_responses import WhatsAppReply
from core.config import settings

COLLECTION_URL_RE = re.compile(
    r"(?:https?://[^\s/]+)?/?([a-z0-9-]{1,48})/collections/([a-z0-9-]{1,48})(?:\b|/|\?|#|$)",
    re.IGNORECASE,
)
COLLECTION_UUID_RE = re.compile(
    r"\b(?:pay|collection)\s+([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
    re.IGNORECASE,
)
COLLECTION_SHORT_REF_RE = re.compile(
    r"^(?:pay|collection)\s+([a-z0-9-]{1,48})/([a-z0-9-]{1,48})$",
    re.IGNORECASE,
)
EDIT_FIELD_RE = re.compile(r"^edit\s+(\d+)$", re.IGNORECASE)
BALANCE_RE = re.compile(r"^balance(?:\s+(.+))?$", re.IGNORECASE)
BROWSE_SITES_RE = re.compile(r"^(?:sites|browse|browse\s+sites|directory)$", re.IGNORECASE)
VIEW_SITE_RE = re.compile(r"^(?:site|view\s+site|collections)\s+([a-z0-9-]{1,64})$", re.IGNORECASE)
SUBSCRIBE_SITE_RE = re.compile(r"^(?:subscribe|follow)\s+([a-z0-9-]{1,64})$", re.IGNORECASE)
UNSUBSCRIBE_SITE_RE = re.compile(r"^(?:unsubscribe|unfollow)\s+([a-z0-9-]{1,64})$", re.IGNORECASE)
SUBSCRIPTIONS_LIST_RE = re.compile(r"^(?:subscriptions|following|my\s+subscriptions|my\s+sites)$", re.IGNORECASE)
RECEIPTS_RE = re.compile(r"^(?:receipts|my\s+receipts|my\s+payments|history)$", re.IGNORECASE)
NOTIFY_RE = re.compile(r"^(?:notify|notifications)(?:\s+(whatsapp|email|both))?$", re.IGNORECASE)


def _session_context(session: WhatsAppSession | None) -> dict[str, Any]:
    if not session or not session.context_json:
        return {}
    try:
        parsed = json.loads(session.context_json)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


async def _find_published_site(db: AsyncSession, slug_or_query: str) -> Site | None:
    clean = (slug_or_query or "").strip().lower().lstrip("/")
    if not clean:
        return None
    site = (
        await db.execute(
            select(Site).where(Site.slug == clean, Site.status == "published")
        )
    ).scalars().first()
    return site


async def resolve_collection_target(
    db: AsyncSession, body: str, button_id: str | None = None
) -> tuple[Site, SiteCollection] | None:
    """Resolve a published collection from an interactive button, URL, site/slug pair, or UUID command."""
    if button_id and button_id.startswith("pay_col:"):
        raw_id = button_id.split(":", 1)[1].strip()
        try:
            cid = UUID(raw_id)
        except ValueError:
            return None
        row = (
            await db.execute(
                select(Site, SiteCollection)
                .join(SiteCollection, SiteCollection.site_id == Site.id)
                .where(
                    SiteCollection.id == cid,
                    SiteCollection.status == "published",
                    Site.fossapay_setup_status == "ready",
                )
            )
        ).first()
        if row:
            return row[0], row[1]
        return None

    text = (body or "").strip()
    if not text:
        return None

    m_url = COLLECTION_URL_RE.search(text)
    if m_url:
        site_slug = m_url.group(1).lower()
        col_slug = m_url.group(2).lower()
        try:
            return await collection_service.get_public_collection(db, site_slug, col_slug)
        except HTTPException:
            return None

    m_short = COLLECTION_SHORT_REF_RE.fullmatch(text)
    if m_short:
        try:
            return await collection_service.get_public_collection(
                db, m_short.group(1).lower(), m_short.group(2).lower()
            )
        except HTTPException:
            return None

    m_uuid = COLLECTION_UUID_RE.search(text)
    if m_uuid:
        try:
            cid = UUID(m_uuid.group(1))
        except ValueError:
            return None
        row = (
            await db.execute(
                select(Site, SiteCollection)
                .join(SiteCollection, SiteCollection.site_id == Site.id)
                .where(
                    SiteCollection.id == cid,
                    SiteCollection.status == "published",
                    Site.fossapay_setup_status == "ready",
                )
            )
        ).first()
        if row:
            return row[0], row[1]
    return None


def _prompt_for_field(field: dict[str, Any], index: int, total: int) -> WhatsAppReply:
    req = "" if field.get("required") else " (optional — reply `skip` to leave blank)"
    ftype = field.get("type")
    label = field["label"]
    header = f"Step {index + 1} of {total}: *{label}*{req}"
    if ftype == "select":
        options = list(field.get("options") or [])
        opts_lines = "\n".join(f"{i}. {opt}" for i, opt in enumerate(options, 1))
        text = f"{header}\nReply with the option number or tap below:\n{opts_lines}\n\nReply `cancel` anytime."
        if 1 <= len(options) <= 3:
            btn_opts = [(f"form_opt:{i}", str(opt)[:20]) for i, opt in enumerate(options, 1)]
            return WhatsAppReply(text, buttons(text[:980], btn_opts, footer="Tap an option or reply cancel"))
        if 4 <= len(options) <= 10:
            rows = [(f"form_opt:{i}", str(opt)[:24], f"Option {i}") for i, opt in enumerate(options, 1)]
            return WhatsAppReply(text, list_message(text[:980], "Choose option", rows))
        return WhatsAppReply(text)
    if ftype == "checkbox":
        text = f"{header}\nTap *Yes* or *No* below."
        return WhatsAppReply(
            text,
            buttons(text, [("form_opt:yes", "Yes"), ("form_opt:no", "No"), ("cancel", "Cancel")]),
        )
    text = f"{header}\nReply `cancel` anytime."
    return WhatsAppReply(text)


def _parse_single_field_input(
    field: dict[str, Any], raw_body: str, button_id: str | None = None
) -> tuple[bool, Any, str | None]:
    text = (raw_body or "").strip()
    if button_id and button_id.startswith("form_opt:"):
        text = button_id.split(":", 1)[1].strip()
    if text.lower() == "skip" and not field.get("required"):
        return True, None, None

    ftype = field.get("type")
    candidate: Any = text
    if ftype == "select":
        options = list(field.get("options") or [])
        if text.isdigit():
            idx = int(text) - 1
            if 0 <= idx < len(options):
                candidate = options[idx]
    elif ftype == "checkbox":
        low = text.lower()
        if low in {"yes", "y", "true", "1"}:
            candidate = True
        elif low in {"no", "n", "false", "0"}:
            candidate = False
        else:
            return False, None, f"Please reply *Yes* or *No* for {field['label']}."

    try:
        validated = collection_service.validate_form_responses(
            [field], {field["id"]: candidate}
        )
        return True, validated.get(field["id"]), None
    except HTTPException as exc:
        return False, None, str(exc.detail)


def _confirmation_summary(
    site: Site,
    collection: SiteCollection,
    answers: dict[str, Any],
) -> WhatsAppReply:
    lines = [
        f"*{site.name} — {collection.name}*",
        f"Amount: *{format_ngn(collection.amount_ngn)}*",
    ]
    if collection.form_fields:
        lines.append("")
        for idx, f in enumerate(collection.form_fields, 1):
            val = answers.get(f["id"])
            display = ("Yes" if val else "No") if isinstance(val, bool) else (val or "—")
            lines.append(f"{idx}. {f['label']}: {display}")
        lines.append("\nReply *confirm* to get bank transfer & payment details, *edit <number>* to change an answer, or *cancel*.")
    else:
        lines.append("\nReply *confirm* to get bank transfer & payment details, or *cancel*.")
    text = "\n".join(lines)
    return WhatsAppReply(
        text,
        buttons(
            text[:980],
            [("confirm_collection", "Confirm & Pay"), ("cancel", "Cancel")],
            footer=f"Veil · {site.name}"[:60],
        ),
    )


async def _create_collection_checkout_for_whatsapp(
    db: AsyncSession,
    *,
    phone: str,
    site: Site,
    collection: SiteCollection,
    answers: dict[str, Any],
    context: dict[str, Any],
    session: WhatsAppSession,
) -> WhatsAppReply:
    # Idempotency guard: if confirm was already executed for this session, reuse existing intent.
    existing_intent_id = context.get("payment_intent_id")
    if existing_intent_id:
        intent = await db.get(PaymentIntent, UUID(existing_intent_id))
        if intent is not None:
            return await _format_whatsapp_checkout_reply(db, site, collection, intent, phone=phone)

    if site.fossapay_setup_status != "ready" or not site.fossapay_split_code:
        return WhatsAppReply("This collection is not currently connected to an active settlement wallet.")

    owner = await db.get(User, site.owner_id)
    if owner is None:
        return WhatsAppReply("Collection owner could not be found.")

    has_solana_wallet = True
    try:
        Pubkey.from_string(owner.address)
    except ValueError:
        has_solana_wallet = False

    clean_values = collection_service.validate_form_responses(collection.form_fields, answers)
    linked = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.phone_e164 == phone))
    ).scalars().first()

    payer_email = clean_values.get("email") if isinstance(clean_values.get("email"), str) else None
    payer_name = None
    for key in ("full_name", "student_name", "name"):
        if isinstance(clean_values.get(key), str) and clean_values[key].strip():
            payer_name = clean_values[key].strip()[:120]
            break

    submission = SiteCollectionSubmission(
        collection_id=collection.id,
        user_id=linked.merchant_id if linked else None,
        payer_name=payer_name,
        payer_email=payer_email.lower() if payer_email else None,
        payer_phone_e164=phone,
        source="whatsapp",
        fee_bearer=collection.fee_bearer,
        response_data=clean_values,
    )
    db.add(submission)
    await db.flush()

    intent = await create_payment_intent(
        db=db,
        user_id=owner.id,
        recipient_address=owner.address,
        amount_ngn=Decimal(collection.amount_ngn),
        merchant_ref=f"site-collection:{collection.id}:{submission.id}",
        token="USDC",
        memo=f"{site.name}: {collection.name}"[:120],
        source="site_collection",
        receive_mode="public",
        settlement_target="crypto" if has_solana_wallet else "fiat",
        site_collection_id=collection.id,
        commit=False,
    )
    submission.payment_intent_id = intent.id
    invite_id_raw = context.get("invite_id")
    if invite_id_raw:
        try:
            from app.models.site_collection import SiteCollectionInvite

            wa_invite = await db.get(SiteCollectionInvite, UUID(invite_id_raw))
            if wa_invite is not None and wa_invite.status != "revoked":
                wa_invite.submission_id = submission.id
                wa_invite.updated_at = utc_now()
                db.add(wa_invite)
        except ValueError:
            pass
    context["submission_id"] = str(submission.id)
    context["payment_intent_id"] = str(intent.id)
    session.state = "collection_checkout_created"
    session.context_json = json.dumps(context)
    session.updated_at = datetime.now(timezone.utc)
    db.add(session)
    await db.commit()
    await db.refresh(intent)
    return await _format_whatsapp_checkout_reply(
        db, site, collection, intent, phone=phone, has_solana_wallet=has_solana_wallet
    )


async def _format_whatsapp_checkout_reply(
    db: AsyncSession,
    site: Site,
    collection: SiteCollection,
    intent: PaymentIntent,
    *,
    phone: str | None = None,
    has_solana_wallet: bool = True,
) -> WhatsAppReply:
    checkout_url = f"{settings.FRONTEND_URL.rstrip('/')}/pay/{intent.id}"
    lines = [
        f"*{site.name} — {collection.name}*",
        f"Base amount: *{format_ngn(collection.amount_ngn)}*",
    ]

    if "fossapay" in settings.whatsapp_payment_methods:
        from app.routers.payments import _ensure_intent_fiat_checkout

        try:
            fiat = await _ensure_intent_fiat_checkout(
                db, intent, fee_bearer=collection.fee_bearer  # type: ignore[arg-type]
            )
            payable = fiat.amount_payable or fiat.amount or str(collection.amount_ngn)
            lines.extend(
                [
                    "",
                    "*Recommended: Pay by Bank Transfer (FossaPay)*",
                    f"Bank: *{fiat.bank_name or 'FossaPay Virtual Account'}*",
                    f"Account Number: *{fiat.account_number or 'Pending'}*",
                    f"Account Name: {fiat.account_name or site.name}",
                    f"Exact Transfer Amount: *{format_ngn(payable)}*",
                ]
            )
            if collection.fee_bearer == "customer" and fiat.fee:
                lines.append(f"(Includes checkout fee: {format_ngn(fiat.fee)})")
            lines.append(
                "\nPayment is confirmed automatically once FossaPay verifies the transfer — you'll get your official receipt right here in WhatsApp. Sending a chat message or image does not mark it paid."
            )
        except (FossaPayError, HTTPException) as exc:
            logger.warning("WhatsApp FossaPay checkout creation failed for intent {}: {}", intent.id, exc)
            lines.append(
                "\nBank transfer details could not be generated automatically right now. Use the checkout page below to generate or retry:"
            )

    if has_solana_wallet:
        lines.extend(
            [
                "",
                "*Alternative: Pay with Crypto (USDC / Paj Cash)*",
                "Requires wallet signing in your browser — payment completes only after on-chain confirmation:",
                checkout_url,
            ]
        )

    text = "\n".join(lines)
    action_buttons: list[tuple[str, str]] = [(f"check_intent:{intent.id}", "Check status")]
    if phone:
        already_sub = await is_subscribed_to_site(db, site_id=site.id, phone_e164=phone)
        if not already_sub:
            action_buttons.append((f"sub_site:{site.id}", f"Follow {site.name[:13]}"[:20]))
    action_buttons.append(("my_receipts", "My receipts"))
    return WhatsAppReply(
        text,
        buttons(text[:980], action_buttons[:3], footer="Tap Check status after transfer"),
    )


async def _handle_browse_sites(db: AsyncSession) -> WhatsAppReply:
    sites = (
        await db.execute(
            select(Site)
            .where(Site.status == "published")
            .order_by(desc(Site.published_at), desc(Site.created_at))
            .limit(10)
        )
    ).scalars().all()
    if not sites:
        return WhatsAppReply(
            "No published Veil sites are available yet. If an organization sent you a collection link, paste it here anytime to pay."
        )

    site_ids = [s.id for s in sites]
    col_counts_rows = (
        await db.execute(
            select(SiteCollection.site_id, func.count(SiteCollection.id))
            .where(
                SiteCollection.site_id.in_(site_ids),
                SiteCollection.status == "published",
                SiteCollection.visibility == "public",
            )
            .group_by(SiteCollection.site_id)
        )
    ).all()
    col_counts = {row[0]: int(row[1]) for row in col_counts_rows}

    lines = ["*Published Sites on Veil*\nTap a site below to view its collections or follow for new alerts:"]
    rows: list[tuple[str, str, str]] = []
    for s in sites:
        cnt = col_counts.get(s.id, 0)
        cnt_label = f"{cnt} collection{'s' if cnt != 1 else ''}"
        lines.append(f"• *{s.name}* (`site {s.slug}`) — {cnt_label}")
        rows.append((f"view_site:{s.slug}", s.name[:24], f"{cnt_label} · /{s.slug}"[:72]))

    text = "\n".join(lines)
    return WhatsAppReply(text, list_message(text[:980], "Choose a site", rows))


async def _handle_view_site(
    db: AsyncSession, *, slug: str, phone: str, user: User | None
) -> WhatsAppReply:
    site = await _find_published_site(db, slug)
    if site is None:
        return WhatsAppReply(
            f"I couldn't find a published site for `{slug}`.",
            buttons(
                f"No published site matched `{slug}`. Browse available sites below.",
                [("browse_sites", "Browse sites"), ("my_subscriptions", "My subscriptions")],
            ),
        )

    cols = (
        await db.execute(
            select(SiteCollection)
            .where(
                SiteCollection.site_id == site.id,
                SiteCollection.status == "published",
                SiteCollection.visibility == "public",
            )
            .order_by(desc(SiteCollection.published_at), desc(SiteCollection.created_at))
            .limit(9)
        )
    ).scalars().all()

    subscribed = await is_subscribed_to_site(db, site_id=site.id, user=user, phone_e164=phone)
    sub_badge = "Subscribed ✅" if subscribed else "Not subscribed"
    lines = [f"*{site.name}* (`/{site.slug}`)", f"Alerts: {sub_badge}"]

    if not cols:
        lines.append("\nNo open collections right now. Follow this site to get notified automatically as soon as one is published.")
        text = "\n".join(lines)
        toggle_btn = (
            (f"unsub_site:{site.id}", "Unsubscribe")
            if subscribed
            else (f"sub_site:{site.id}", "Subscribe to alerts")
        )
        return WhatsAppReply(
            text,
            buttons(text[:980], [toggle_btn, ("browse_sites", "Browse sites")]),
        )

    lines.append("\nTap a collection below to pay right here in WhatsApp:")
    rows: list[tuple[str, str, str]] = []
    for c in cols:
        amt = format_ngn(c.amount_ngn)
        lines.append(f"• *{c.name}* — {amt}")
        desc_text = f"{amt} · {(c.description or 'Tap to pay in WhatsApp').strip()}"
        rows.append((f"pay_col:{c.id}", c.name[:24], desc_text[:72]))

    if subscribed:
        rows.append((f"unsub_site:{site.id}", "Unsubscribe alerts", f"Stop new-collection alerts from {site.name}"[:72]))
    else:
        rows.append((f"sub_site:{site.id}", "Subscribe to alerts", f"Get notified when {site.name} posts collections"[:72]))

    text = "\n".join(lines)
    return WhatsAppReply(text, list_message(text[:980], "Open options", rows[:10]))


async def _handle_subscribe_action(
    db: AsyncSession,
    *,
    site: Site | None,
    site_ref: str,
    phone: str,
    user: User | None,
    subscribe: bool,
) -> WhatsAppReply:
    if site is None:
        return WhatsAppReply(
            f"I couldn't find a published site matching `{site_ref}`.",
            buttons(
                f"No published site matched `{site_ref}`.",
                [("browse_sites", "Browse sites"), ("my_subscriptions", "My subscriptions")],
            ),
        )

    if subscribe:
        sub, created = await subscribe_to_site(db, site=site, user=user, phone_e164=phone)
        text = (
            f"🔔 *Subscribed to {site.name}*\n"
            f"You'll be notified via *{sub.channel}* whenever {site.name} publishes a new collection."
            if created
            else f"✅ You're already subscribed to *{site.name}* ({sub.channel})."
        )
        return WhatsAppReply(
            text,
            buttons(
                text[:980],
                [
                    (f"view_site:{site.slug}", "View collections"),
                    ("my_subscriptions", "My subscriptions"),
                    (f"unsub_site:{site.id}", "Unsubscribe"),
                ],
                footer="Veil · Site alerts",
            ),
        )

    removed = await unsubscribe_from_site(db, site=site, user=user, phone_e164=phone)
    text = (
        f"Unsubscribed from *{site.name}*. You won't receive new-collection alerts from them."
        if removed
        else f"You aren't currently subscribed to *{site.name}*."
    )
    return WhatsAppReply(
        text,
        buttons(
            text[:980],
            [
                (f"sub_site:{site.id}", "Re-subscribe"),
                ("browse_sites", "Browse sites"),
                ("my_subscriptions", "My subscriptions"),
            ],
        ),
    )


async def _handle_list_subscriptions(
    db: AsyncSession, *, phone: str, user: User | None
) -> WhatsAppReply:
    subs = await list_user_subscriptions(db, user=user, phone_e164=phone)
    if not subs:
        text = "You're not following any sites yet. Tap *Browse sites* to discover sites and get notified when new collections go live."
        return WhatsAppReply(
            text,
            buttons(text, [("browse_sites", "Browse sites"), ("my_receipts", "My receipts")]),
        )

    lines = ["*Your Subscribed Sites*\nTap a site to view its collections or unsubscribe:"]
    rows: list[tuple[str, str, str]] = []
    for sub, site in subs[:10]:
        lines.append(f"• *{site.name}* (`/{site.slug}`) — {sub.channel}")
        rows.append((f"view_site:{site.slug}", site.name[:24], f"Alerts via {sub.channel} · /{site.slug}"[:72]))
    text = "\n".join(lines)
    return WhatsAppReply(text, list_message(text[:980], "Subscribed sites", rows))


async def _handle_my_receipts(
    db: AsyncSession, *, phone: str, user: User | None
) -> WhatsAppReply:
    conditions = [SiteCollectionSubmission.payer_phone_e164 == phone]
    if user is not None:
        conditions.append(SiteCollectionSubmission.user_id == user.id)
        if user.email:
            conditions.append(SiteCollectionSubmission.payer_email == user.email.strip().lower())

    rows = (
        await db.execute(
            select(SiteCollectionSubmission, SiteCollection, Site, PaymentIntent, SiteCollectionReceipt)
            .join(SiteCollection, SiteCollection.id == SiteCollectionSubmission.collection_id)
            .join(Site, Site.id == SiteCollection.site_id)
            .outerjoin(PaymentIntent, PaymentIntent.id == SiteCollectionSubmission.payment_intent_id)
            .outerjoin(SiteCollectionReceipt, SiteCollectionReceipt.payment_intent_id == PaymentIntent.id)
            .where(or_(*conditions))
            .order_by(desc(SiteCollectionSubmission.created_at))
            .limit(5)
        )
    ).all()

    if not rows:
        text = "No collection payments or receipts found for this WhatsApp number yet."
        return WhatsAppReply(
            text,
            buttons(text, [("browse_sites", "Browse sites"), ("my_subscriptions", "Subscriptions")]),
        )

    lines = ["*Your Recent Receipts & Payments*"]
    pending_intent_id: UUID | None = None
    for sub, col, site, intent, receipt in rows:
        status_raw = intent.status if intent else "pending"
        if status_raw in {"funded", "claimed"}:
            badge = f"✅ Paid · `{receipt.receipt_number}`" if receipt else "✅ Paid"
        elif status_raw == "created":
            badge = "⏳ Pending transfer"
            if pending_intent_id is None and intent is not None:
                pending_intent_id = intent.id
        else:
            badge = f"⚠️ {status_raw.capitalize()}"
        amt = format_ngn(intent.amount_ngn if intent else col.amount_ngn)
        lines.append(f"• *{site.name} — {col.name}*\n  {amt} · {badge}")

    text = "\n".join(lines)
    btns: list[tuple[str, str]] = []
    if pending_intent_id is not None:
        btns.append((f"check_intent:{pending_intent_id}", "Check pending"))
    btns.append(("browse_sites", "Browse sites"))
    btns.append(("my_subscriptions", "Subscriptions"))
    return WhatsAppReply(text, buttons(text[:980], btns[:3], footer="Veil · Receipts"))


async def _handle_check_intent_status(
    db: AsyncSession, *, intent_id_raw: str, phone: str, user: User | None
) -> WhatsAppReply:
    try:
        intent_uuid = UUID(intent_id_raw)
    except ValueError:
        return WhatsAppReply("That payment reference isn't valid.")

    intent = await db.get(PaymentIntent, intent_uuid)
    if intent is None:
        return WhatsAppReply("Payment reference not found.")

    # Verify sender owns this submission (or is the merchant) to prevent cross-user leakage.
    submission = (
        await db.execute(
            select(SiteCollectionSubmission).where(
                SiteCollectionSubmission.payment_intent_id == intent.id
            )
        )
    ).scalars().first()
    is_owner = user is not None and intent.user_id == user.id
    is_payer = submission is not None and (
        submission.payer_phone_e164 == phone
        or (user is not None and submission.user_id == user.id)
    )
    if not is_owner and not is_payer:
        return WhatsAppReply("You don't have permission to view that payment.")

    col = await db.get(SiteCollection, intent.site_collection_id) if intent.site_collection_id else None
    site = await db.get(Site, col.site_id) if col else None
    title = f"{site.name} — {col.name}" if site and col else (intent.memo or "Veil payment")
    amt = format_ngn(intent.amount_ngn or (col.amount_ngn if col else 0))

    if intent.status in {"funded", "claimed"}:
        receipt = (
            await db.execute(
                select(SiteCollectionReceipt).where(
                    SiteCollectionReceipt.payment_intent_id == intent.id
                )
            )
        ).scalars().first()
        rcp_line = f"\nReceipt #: `{receipt.receipt_number}`" if receipt else ""
        text = f"✅ *Payment confirmed*\n*{title}*\nAmount: *{amt}*{rcp_line}"
        return WhatsAppReply(
            text,
            buttons(text[:980], [("my_receipts", "My receipts"), ("browse_sites", "Browse sites")]),
        )

    if intent.status == "created":
        fiat = (
            await db.execute(
                select(FiatPayment)
                .where(FiatPayment.payment_intent_id == intent.id)
                .order_by(desc(FiatPayment.created_at))
                .limit(1)
            )
        ).scalars().first()
        acct_info = ""
        if fiat and fiat.account_number:
            payable = format_ngn(fiat.amount_payable or fiat.amount or intent.amount_ngn)
            acct_info = (
                f"\n\nBank: *{fiat.bank_name or 'FossaPay'}*\n"
                f"Account: *{fiat.account_number}*\n"
                f"Amount: *{payable}*"
            )
        text = (
            f"⏳ *Waiting for bank transfer*\n*{title}*\nAmount: *{amt}*{acct_info}\n\n"
            "Once your transfer clears, we'll automatically send your receipt here."
        )
        return WhatsAppReply(
            text,
            buttons(
                text[:980],
                [(f"check_intent:{intent.id}", "Refresh status"), ("my_receipts", "My receipts")],
            ),
        )

    text = f"⚠️ Payment status for *{title}* ({amt}): *{intent.status}*."
    return WhatsAppReply(
        text,
        buttons(text[:980], [("browse_sites", "Browse sites"), ("my_receipts", "My receipts")]),
    )


async def handle_whatsapp_notify_command(
    db: AsyncSession,
    *,
    user: User,
    raw_body: str,
    button_id: str | None = None,
) -> WhatsAppReply | None:
    """Allow linked users to inspect or switch their notification channel right inside WhatsApp."""
    chosen: str | None = None
    if button_id and button_id.startswith("set_notify:"):
        chosen = button_id.split(":", 1)[1].strip().lower()
    else:
        match = NOTIFY_RE.fullmatch((raw_body or "").strip())
        if not match:
            return None
        chosen = (match.group(1) or "").strip().lower() or None

    if chosen and chosen in VALID_NOTIFICATION_CHANNELS:
        user.notification_channel = chosen
        user.updated_at = utc_now()
        db.add(user)
        await db.commit()
        await db.refresh(user)
        note = ""
        if chosen in {"email", "both"} and not user.email:
            note = (
                f"\n\nNote: Add your email in Veil Settings so email alerts can reach you:\n"
                f"{settings.FRONTEND_URL.rstrip('/')}/settings"
            )
        text = f"✅ Notification channel updated to *{chosen.title()}*.{note}"
        return WhatsAppReply(
            text,
            buttons(
                text[:980],
                [
                    ("set_notify:whatsapp", "WhatsApp"),
                    ("set_notify:email", "Email"),
                    ("set_notify:both", "Both"),
                ],
                footer="Default: WhatsApp",
            ),
        )

    current = effective_notification_channel(user)
    email_line = f"Email: {user.email}" if user.email else "Email: not set yet"
    text = (
        f"*Notification Preferences*\n"
        f"Current channel: *{current.title()}* (default: WhatsApp)\n"
        f"{email_line}\n\n"
        "Tap below to choose how you want to receive Veil alerts:"
    )
    return WhatsAppReply(
        text,
        buttons(
            text[:980],
            [
                ("set_notify:whatsapp", "WhatsApp"),
                ("set_notify:email", "Email"),
                ("set_notify:both", "Both"),
            ],
            footer="Veil · Notifications",
        ),
    )


async def handle_whatsapp_collection_message(
    db: AsyncSession,
    *,
    phone: str,
    body: str,
    button_id: str | None = None,
) -> str | None:
    """Handle incoming collection, browse, subscription, and receipt flows for any WhatsApp user."""
    now = datetime.now(timezone.utc)
    linked = (
        await db.execute(select(WhatsAppLink).where(WhatsAppLink.phone_e164 == phone))
    ).scalars().first()
    linked_user = await db.get(User, linked.merchant_id) if linked else None

    cmd = (button_id or body or "").strip()
    low = cmd.lower()

    # Interactive one-tap actions (always take precedence even outside active form session)
    if button_id == "browse_sites" or BROWSE_SITES_RE.fullmatch(body.strip()):
        return await _handle_browse_sites(db)

    if button_id and button_id.startswith("view_site:"):
        return await _handle_view_site(
            db, slug=button_id.split(":", 1)[1], phone=phone, user=linked_user
        )
    m_view = VIEW_SITE_RE.fullmatch(body.strip())
    if m_view:
        return await _handle_view_site(db, slug=m_view.group(1), phone=phone, user=linked_user)

    if button_id and button_id.startswith("sub_site:"):
        raw_sid = button_id.split(":", 1)[1].strip()
        try:
            site = await db.get(Site, UUID(raw_sid))
        except ValueError:
            site = None
        if site and site.status != "published":
            site = None
        return await _handle_subscribe_action(
            db, site=site, site_ref=raw_sid, phone=phone, user=linked_user, subscribe=True
        )
    m_sub = SUBSCRIBE_SITE_RE.fullmatch(body.strip())
    if m_sub:
        site = await _find_published_site(db, m_sub.group(1))
        return await _handle_subscribe_action(
            db, site=site, site_ref=m_sub.group(1), phone=phone, user=linked_user, subscribe=True
        )

    if button_id and button_id.startswith("unsub_site:"):
        raw_sid = button_id.split(":", 1)[1].strip()
        try:
            site = await db.get(Site, UUID(raw_sid))
        except ValueError:
            site = None
        return await _handle_subscribe_action(
            db, site=site, site_ref=raw_sid, phone=phone, user=linked_user, subscribe=False
        )
    m_unsub = UNSUBSCRIBE_SITE_RE.fullmatch(body.strip())
    if m_unsub:
        site = await _find_published_site(db, m_unsub.group(1))
        return await _handle_subscribe_action(
            db, site=site, site_ref=m_unsub.group(1), phone=phone, user=linked_user, subscribe=False
        )

    if button_id == "my_subscriptions" or SUBSCRIPTIONS_LIST_RE.fullmatch(body.strip()):
        return await _handle_list_subscriptions(db, phone=phone, user=linked_user)

    if button_id == "my_receipts" or RECEIPTS_RE.fullmatch(body.strip()):
        return await _handle_my_receipts(db, phone=phone, user=linked_user)

    if button_id and button_id.startswith("check_intent:"):
        return await _handle_check_intent_status(
            db,
            intent_id_raw=button_id.split(":", 1)[1].strip(),
            phone=phone,
            user=linked_user,
        )

    session = await db.get(WhatsAppSession, phone)
    if session and session.state.startswith("collection_"):
        exp = session.expires_at
        if exp is not None:
            exp_utc = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp
            if now > exp_utc:
                await db.delete(session)
                await db.commit()
                return WhatsAppReply(
                    "Your collection checkout session expired. Send the collection link again or browse sites below to restart.",
                    buttons(
                        "Your checkout session expired.",
                        [("browse_sites", "Browse sites"), ("my_receipts", "My receipts")],
                    ),
                )

    # Check if starting a new collection checkout flow from link/ID/button
    target = await resolve_collection_target(db, body, button_id=button_id)
    if target is not None:
        site, collection = target
        invite_tok: str | None = None
        access_tok: str | None = None
        url_match = re.search(r"https?://[^\s]+", body or "")
        if url_match:
            qs = parse_qs(urlsplit(url_match.group(0)).query)
            invite_tok = (qs.get("invite") or [None])[0]
            access_tok = (qs.get("access") or [None])[0]
        try:
            _, matched_invite = await collection_service.authorize_collection_access(
                db,
                site=site,
                collection=collection,
                current_user=linked_user,
                phone_e164=phone,
                invite_token=invite_tok,
                access_token=access_tok,
            )
        except HTTPException as exc:
            return WhatsAppReply(f"🔒 {exc.detail}")
        if session:
            await db.delete(session)
            await db.flush()
        answers: dict[str, Any] = {}
        state = (
            "collection_awaiting_form"
            if collection.form_fields
            else "collection_awaiting_confirm"
        )
        ctx = {
            "site_id": str(site.id),
            "collection_id": str(collection.id),
            "invite_id": str(matched_invite.id) if matched_invite else None,
            "field_index": 0,
            "answers": answers,
            "editing_index": None,
        }
        new_session = WhatsAppSession(
            phone_e164=phone,
            state=state,
            context_json=json.dumps(ctx),
            expires_at=now + timedelta(minutes=30),
            updated_at=now,
        )
        db.add(new_session)
        await db.commit()
        if collection.form_fields:
            first_prompt = _prompt_for_field(collection.form_fields[0], 0, len(collection.form_fields))
            intro = f"Starting checkout for *{site.name} — {collection.name}* ({format_ngn(collection.amount_ngn)}).\n\n{first_prompt}"
            if first_prompt.interactive:
                # Re-attach interactive payload with full intro text
                updated_interactive = json.loads(json.dumps(first_prompt.interactive))
                updated_interactive["interactive"]["body"]["text"] = intro[:980]
                return WhatsAppReply(intro, updated_interactive)
            return WhatsAppReply(intro)
        return _confirmation_summary(site, collection, answers)

    if not session or not session.state.startswith("collection_"):
        return None

    ctx = _session_context(session)
    site_id_raw = ctx.get("site_id")
    col_id_raw = ctx.get("collection_id")
    if not site_id_raw or not col_id_raw:
        await db.delete(session)
        await db.commit()
        return "Your checkout session could not be resumed. Send the collection link again."

    site = await db.get(Site, UUID(site_id_raw))
    collection = await db.get(SiteCollection, UUID(col_id_raw))
    if site is None or collection is None or collection.status != "published":
        await db.delete(session)
        await db.commit()
        return "This collection is no longer available."

    if low == "cancel":
        await db.delete(session)
        await db.commit()
        return WhatsAppReply(
            "Collection checkout cancelled. No payment was created.",
            buttons(
                "Collection checkout cancelled. No payment was created.",
                [("browse_sites", "Browse sites"), ("my_receipts", "My receipts")],
            ),
        )

    answers = dict(ctx.get("answers") or {})

    if session.state == "collection_checkout_created":
        if low in {"confirm", "status", "details"}:
            return await _create_collection_checkout_for_whatsapp(
                db,
                phone=phone,
                site=site,
                collection=collection,
                answers=answers,
                context=ctx,
                session=session,
            )
        return "Your checkout details have already been sent above. Send another collection link, reply *sites* to browse, or reply *cancel* to clear this session."

    if session.state == "collection_awaiting_confirm":
        if low in {"confirm", "yes", "pay", "confirm_collection"}:
            return await _create_collection_checkout_for_whatsapp(
                db,
                phone=phone,
                site=site,
                collection=collection,
                answers=answers,
                context=ctx,
                session=session,
            )
        m_edit = EDIT_FIELD_RE.fullmatch(cmd)
        if m_edit and collection.form_fields:
            idx = int(m_edit.group(1)) - 1
            if 0 <= idx < len(collection.form_fields):
                ctx["editing_index"] = idx
                session.state = "collection_awaiting_form"
                session.context_json = json.dumps(ctx)
                session.updated_at = now
                db.add(session)
                await db.commit()
                return _prompt_for_field(collection.form_fields[idx], idx, len(collection.form_fields))
            return f"Choose a field number between 1 and {len(collection.form_fields)}."
        return "Reply *confirm* to generate payment details, *edit <number>* to change an answer, or *cancel*."

    # session.state == "collection_awaiting_form"
    fields = list(collection.form_fields or [])
    if not fields:
        session.state = "collection_awaiting_confirm"
        session.updated_at = now
        db.add(session)
        await db.commit()
        return _confirmation_summary(site, collection, answers)

    editing_idx = ctx.get("editing_index")
    idx = int(editing_idx) if editing_idx is not None else int(ctx.get("field_index") or 0)
    if idx < 0 or idx >= len(fields):
        session.state = "collection_awaiting_confirm"
        ctx["editing_index"] = None
        session.context_json = json.dumps(ctx)
        session.updated_at = now
        db.add(session)
        await db.commit()
        return _confirmation_summary(site, collection, answers)

    current_field = fields[idx]
    ok, parsed_value, err_msg = _parse_single_field_input(current_field, body, button_id=button_id)
    if not ok:
        retry_prompt = _prompt_for_field(current_field, idx, len(fields))
        msg = f"{err_msg}\n\n{retry_prompt}"
        if retry_prompt.interactive:
            updated_interactive = json.loads(json.dumps(retry_prompt.interactive))
            updated_interactive["interactive"]["body"]["text"] = msg[:980]
            return WhatsAppReply(msg, updated_interactive)
        return WhatsAppReply(msg)

    if parsed_value is None:
        answers.pop(current_field["id"], None)
    else:
        answers[current_field["id"]] = parsed_value
    ctx["answers"] = answers

    if editing_idx is not None:
        ctx["editing_index"] = None
        session.state = "collection_awaiting_confirm"
        session.context_json = json.dumps(ctx)
        session.updated_at = now
        db.add(session)
        await db.commit()
        return _confirmation_summary(site, collection, answers)

    next_idx = idx + 1
    ctx["field_index"] = next_idx
    if next_idx >= len(fields):
        session.state = "collection_awaiting_confirm"
        session.context_json = json.dumps(ctx)
        session.updated_at = now
        db.add(session)
        await db.commit()
        return _confirmation_summary(site, collection, answers)

    session.context_json = json.dumps(ctx)
    session.updated_at = now
    db.add(session)
    await db.commit()
    return _prompt_for_field(fields[next_idx], next_idx, len(fields))


async def handle_whatsapp_balance_command(
    db: AsyncSession,
    *,
    user: User,
    raw_body: str,
) -> str | None:
    """Handle `balance` / `balance <site-name-or-slug>` strictly for authorized site managers."""
    match = BALANCE_RE.fullmatch((raw_body or "").strip())
    if not match:
        return None

    manageable = await list_manageable_sites(db, user)
    if not manageable:
        return "You do not manage any Veil sites yet. Create a site or ask a site owner to add you as a site admin."

    target_arg = (match.group(1) or "").strip().lower()
    if target_arg:
        matches = [
            (s, role)
            for s, role in manageable
            if s.slug.lower() == target_arg or target_arg in s.name.lower()
        ]
        if not matches:
            return f"No manageable site matching '{match.group(1).strip()}' was found."
        if len(matches) > 1:
            exact = [(s, role) for s, role in matches if s.slug.lower() == target_arg]
            if len(exact) == 1:
                matches = exact
            else:
                choices = "\n".join(f"- {s.name} (`balance {s.slug}`)" for s, _ in matches[:6])
                return f"Multiple sites match that name. Reply with one:\n{choices}"
        chosen_site, _ = matches[0]
    else:
        if len(manageable) > 1:
            choices = "\n".join(f"- {s.name} (`balance {s.slug}`)" for s, _ in manageable[:8])
            return f"You manage multiple sites. Choose one with:\n{choices}"
        chosen_site, _ = manageable[0]

    if chosen_site.fossapay_setup_status != "ready" or not chosen_site.fossapay_wallet_id:
        return f"*{chosen_site.name}* does not have an active FossaPay wallet yet."

    try:
        wallet_data = await FossaPayService().get_fiat_wallet(chosen_site.fossapay_wallet_id)
    except FossaPayError as exc:
        logger.warning("FossaPay wallet balance check failed for site {}: {}", chosen_site.id, exc.message)
        return (
            f"Could not fetch live FossaPay wallet balance for *{chosen_site.name}* right now "
            f"({exc.message})."
        )

    raw_balance = (
        wallet_data.get("availableBalance")
        if wallet_data.get("availableBalance") is not None
        else wallet_data.get("balance")
    )
    if raw_balance is None:
        return f"FossaPay did not return a balance for *{chosen_site.name}* just now."
    currency = wallet_data.get("currency") or "NGN"
    as_of = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"*{chosen_site.name} wallet balance*\n"
        f"Balance: *{currency} {raw_balance}*\n"
        f"As of: {as_of}"
    )


async def _site_admin_users(db: AsyncSession, site: Site) -> list[User]:
    user_ids = {site.owner_id}
    members = (
        await db.execute(
            select(SiteMembership.user_id).where(SiteMembership.site_id == site.id)
        )
    ).scalars().all()
    user_ids.update(members)
    users = (
        await db.execute(select(User).where(User.id.in_(list(user_ids))))
    ).scalars().all()
    return list(users)


async def notify_site_admins_collection_paid(
    db: AsyncSession,
    intent: PaymentIntent,
) -> None:
    """Notify Site owner and site admins on verified online payment honoring their notification channel."""
    if intent.site_collection_id is None or intent.status not in {"funded", "claimed"}:
        return
    try:
        collection = await db.get(SiteCollection, intent.site_collection_id)
        if collection is None:
            return
        site = await db.get(Site, collection.site_id)
        if site is None:
            return
        admins = await _site_admin_users(db, site)
        if not admins:
            return
        route = {
            "fossapay": "FossaPay bank transfer",
            "paj": "Paj Cash",
            "crypto": "Solana crypto",
        }.get(intent.paid_via or "", "Online checkout")
        amount_fmt = format_ngn(intent.amount_ngn or collection.amount_ngn)
        msg = (
            f"*Collection payment confirmed*\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: *{amount_fmt}*\n"
            f"Route: {route}"
        )
        subject = f"Collection payment confirmed — {site.name}: {collection.name} ({amount_fmt})"
        plain_body = (
            f"Collection payment confirmed\n\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: {amount_fmt}\n"
            f"Route: {route}"
        )
        for admin_user in admins:
            await deliver_notification(
                db,
                user=admin_user,
                subject=subject,
                text_body=plain_body,
                whatsapp_text=msg,
                whatsapp_sender=send_whatsapp,
            )
    except Exception:
        logger.exception("Failed notifying site admins for collection payment {}", intent.id)


async def notify_site_admins_historical_approved(
    db: AsyncSession,
    teller: HistoricalTellerSubmission,
) -> None:
    """Send clearly labeled backfill approval alert honoring each site admin's notification preference."""
    try:
        site = await db.get(Site, teller.site_id)
        collection = await db.get(SiteCollection, teller.collection_id)
        if site is None or collection is None:
            return
        admins = await _site_admin_users(db, site)
        if not admins:
            return
        amount_fmt = format_ngn(teller.claimed_amount_ngn or collection.amount_ngn)
        msg = (
            f"*Historical teller approved (backfill — not a new online payment)*\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: *{amount_fmt}*"
        )
        subject = f"Historical teller approved (backfill) — {site.name}: {collection.name}"
        plain_body = (
            f"Historical teller approved (backfill — not a new online payment)\n\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: {amount_fmt}"
        )
        for admin_user in admins:
            await deliver_notification(
                db,
                user=admin_user,
                subject=subject,
                text_body=plain_body,
                whatsapp_text=msg,
                whatsapp_sender=send_whatsapp,
            )
    except Exception:
        logger.exception("Failed notifying site admins for historical teller {}", teller.id)
