import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from loguru import logger
from solders.pubkey import Pubkey
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.site import Site
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCollection,
    SiteCollectionSubmission,
    SiteMembership,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink, WhatsAppSession
from app.services import site_collections as collection_service
from app.services.payment import FossaPayError, FossaPayService
from app.services.payment_intents import create_payment_intent
from app.services.site_memberships import list_manageable_sites
from app.services.whatsapp_client import format_ngn, send_whatsapp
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


def _session_context(session: WhatsAppSession | None) -> dict[str, Any]:
    if not session or not session.context_json:
        return {}
    try:
        parsed = json.loads(session.context_json)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


async def resolve_collection_target(
    db: AsyncSession, body: str
) -> tuple[Site, SiteCollection] | None:
    """Resolve a published collection from an explicit URL, site/slug pair, or UUID command."""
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


def _prompt_for_field(field: dict[str, Any], index: int, total: int) -> str:
    req = "" if field.get("required") else " (optional — reply `skip` to leave blank)"
    ftype = field.get("type")
    label = field["label"]
    header = f"Step {index + 1} of {total}: *{label}*{req}"
    if ftype == "select":
        options = field.get("options") or []
        opts_lines = "\n".join(f"{i}. {opt}" for i, opt in enumerate(options, 1))
        return f"{header}\nReply with the option number or exact text:\n{opts_lines}\n\nReply `cancel` anytime."
    if ftype == "checkbox":
        return f"{header}\nReply *Yes* or *No*.\n\nReply `cancel` anytime."
    return f"{header}\nReply `cancel` anytime."


def _parse_single_field_input(field: dict[str, Any], raw_body: str) -> tuple[bool, Any, str | None]:
    text = (raw_body or "").strip()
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
) -> str:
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
    return "\n".join(lines)


async def _create_collection_checkout_for_whatsapp(
    db: AsyncSession,
    *,
    phone: str,
    site: Site,
    collection: SiteCollection,
    answers: dict[str, Any],
    context: dict[str, Any],
    session: WhatsAppSession,
) -> str:
    # Idempotency guard: if confirm was already executed for this session, reuse existing intent.
    existing_intent_id = context.get("payment_intent_id")
    if existing_intent_id:
        intent = await db.get(PaymentIntent, UUID(existing_intent_id))
        if intent is not None:
            return await _format_whatsapp_checkout_reply(db, site, collection, intent)

    if site.fossapay_setup_status != "ready" or not site.fossapay_split_code:
        return "This collection is not currently connected to an active settlement wallet."

    owner = await db.get(User, site.owner_id)
    if owner is None:
        return "Collection owner could not be found."
    try:
        Pubkey.from_string(owner.address)
    except ValueError:
        return "The site owner must complete Solana wallet setup before accepting collection payments."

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
        settlement_target="crypto",
        site_collection_id=collection.id,
        commit=False,
    )
    submission.payment_intent_id = intent.id
    context["submission_id"] = str(submission.id)
    context["payment_intent_id"] = str(intent.id)
    session.state = "collection_checkout_created"
    session.context_json = json.dumps(context)
    session.updated_at = datetime.now(timezone.utc)
    db.add(session)
    await db.commit()
    await db.refresh(intent)
    return await _format_whatsapp_checkout_reply(db, site, collection, intent)


async def _format_whatsapp_checkout_reply(
    db: AsyncSession,
    site: Site,
    collection: SiteCollection,
    intent: PaymentIntent,
) -> str:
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
                "\nPayment is confirmed automatically once FossaPay verifies the transfer. Sending a chat message or image here does not mark it paid."
            )
        except (FossaPayError, HTTPException) as exc:
            logger.warning("WhatsApp FossaPay checkout creation failed for intent {}: {}", intent.id, exc)
            lines.append(
                "\nBank transfer details could not be generated automatically right now. Use the checkout page below to generate or retry:"
            )

    lines.extend(
        [
            "",
            "*Alternative: Pay with Crypto (USDC / Paj Cash)*",
            "Requires wallet signing in your browser — payment completes only after on-chain confirmation:",
            checkout_url,
        ]
    )
    return "\n".join(lines)


async def handle_whatsapp_collection_message(
    db: AsyncSession,
    *,
    phone: str,
    body: str,
    button_id: str | None = None,
) -> str | None:
    """Handle incoming collection checkout messages regardless of whether sender is a linked merchant."""
    now = datetime.now(timezone.utc)
    session = await db.get(WhatsAppSession, phone)
    if session and session.state.startswith("collection_"):
        exp = session.expires_at
        if exp is not None:
            exp_utc = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp
            if now > exp_utc:
                await db.delete(session)
                await db.commit()
                return "Your collection checkout session expired. Send the collection link again to restart."

    cmd = (button_id or body or "").strip()
    low = cmd.lower()

    # Check if starting a new collection checkout flow from link/ID
    target = await resolve_collection_target(db, body)
    if target is not None:
        site, collection = target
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
            return (
                f"Starting checkout for *{site.name} — {collection.name}* ({format_ngn(collection.amount_ngn)}).\n\n"
                + _prompt_for_field(collection.form_fields[0], 0, len(collection.form_fields))
            )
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
        return "Collection checkout cancelled. No payment was created."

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
        return "Your checkout details have already been sent above. Send another collection link or reply *cancel* to clear this session."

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
    ok, parsed_value, err_msg = _parse_single_field_input(current_field, body)
    if not ok:
        return f"{err_msg}\n\n{_prompt_for_field(current_field, idx, len(fields))}"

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


async def _site_admin_whatsapp_phones(db: AsyncSession, site: Site) -> list[str]:
    user_ids = {site.owner_id}
    members = (
        await db.execute(
            select(SiteMembership.user_id).where(SiteMembership.site_id == site.id)
        )
    ).scalars().all()
    user_ids.update(members)
    links = (
        await db.execute(
            select(WhatsAppLink.phone_e164).where(WhatsAppLink.merchant_id.in_(list(user_ids)))
        )
    ).scalars().all()
    return list(dict.fromkeys(links))


async def notify_site_admins_collection_paid(
    db: AsyncSession,
    intent: PaymentIntent,
) -> None:
    """Notify Site owner and site admins on verified online payment without leaking payer PII."""
    if intent.site_collection_id is None or intent.status not in {"funded", "claimed"}:
        return
    try:
        collection = await db.get(SiteCollection, intent.site_collection_id)
        if collection is None:
            return
        site = await db.get(Site, collection.site_id)
        if site is None:
            return
        phones = await _site_admin_whatsapp_phones(db, site)
        if not phones:
            return
        route = {
            "fossapay": "FossaPay bank transfer",
            "paj": "Paj Cash",
            "crypto": "Solana crypto",
        }.get(intent.paid_via or "", "Online checkout")
        msg = (
            f"*Collection payment confirmed*\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: *{format_ngn(intent.amount_ngn or collection.amount_ngn)}*\n"
            f"Route: {route}"
        )
        for phone in phones:
            await send_whatsapp(phone, msg)
    except Exception:
        logger.exception("Failed notifying site admins for collection payment {}", intent.id)


async def notify_site_admins_historical_approved(
    db: AsyncSession,
    teller: HistoricalTellerSubmission,
) -> None:
    """Send clearly labeled backfill approval alert (never presented as new online inflow)."""
    try:
        site = await db.get(Site, teller.site_id)
        collection = await db.get(SiteCollection, teller.collection_id)
        if site is None or collection is None:
            return
        phones = await _site_admin_whatsapp_phones(db, site)
        if not phones:
            return
        amount = teller.claimed_amount_ngn or collection.amount_ngn
        msg = (
            f"*Historical teller approved (backfill — not a new online payment)*\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: *{format_ngn(amount)}*"
        )
        for phone in phones:
            await send_whatsapp(phone, msg)
    except Exception:
        logger.exception("Failed notifying site admins for historical teller {}", teller.id)
