import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response
from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import MerchantBankAccount, PaymentIntent, SettlementTarget
from app.models.user import User
from app.models.whatsapp import WhatsAppLink, WhatsAppMessage, WhatsAppOutboundMessage, WhatsAppSession
from app.services.payment_intents import create_payment_intent
from app.services.phone_numbers import normalize_phone_number
from app.services.rates import get_rates
from app.services.whatsapp_ai_parser import parse_message_with_gemini
from app.services.whatsapp_decision import record_whatsapp_decision
from app.services.whatsapp_linking import (
    consume_link_code,
    create_setup_token,
    mask_phone,
    verify_whatsapp_auth_challenge,
)
from app.routers.settings import effective_settlement_target
from app.services.whatsapp_client import (
    buttons,
    format_ngn as _format_ngn,
    send_whatsapp as _send_whatsapp,
)
from app.services.whatsapp_parser import ParsedMessage, parse_message
from app.services.whatsapp_collections import (
    handle_whatsapp_balance_command,
    handle_whatsapp_collection_message,
    handle_whatsapp_notify_command,
)
from app.services.whatsapp_responses import (
    button_to_command,
    home_message,
    payment_created,
    payment_review,
)
from core.config import settings
from core.session import get_session
from pydantic import BaseModel
from app.services.whatsapp_client import send_whatsapp

class SendMessageRequest(BaseModel):
    to: str       # e.g. "2349030608288"
    message: str


router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])

MENU = "What would you like to do?"
APOLOGY = "Sorry, Veil couldn't process that just now. Please try again shortly."


def _valid_meta_signature(raw_body: bytes, signature: str, app_secret: str) -> bool:
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, expected)

@router.post("/send")
async def send_direct_message(body: SendMessageRequest):
    await send_whatsapp(body.to, body.message)
    return {"status": "sent", "to": body.to}

@router.get("/webhook")
async def verify_whatsapp_webhook(
    hub_mode: str = Query(alias="hub.mode"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
    hub_challenge: str = Query(alias="hub.challenge"),
):
    verify_token = settings.WHATSAPP_VERIFY_TOKEN
    if (
        hub_mode != "subscribe"
        or not verify_token
        or not hmac.compare_digest(hub_verify_token, verify_token)
    ):
        return Response(status_code=403)
    return PlainTextResponse(content=hub_challenge)


def _time_ago(value: datetime) -> str:
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    seconds = max(0, int((datetime.now(timezone.utc) - aware).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def _token_details(intent: PaymentIntent) -> tuple[str, Decimal]:
    token = "USDC" if intent.mint in settings.known_usdc_mints else "SOL"
    decimals = 6 if token == "USDC" else 9
    amount = Decimal(intent.amount_atomic) / (Decimal(10) ** decimals)
    return token, amount


async def _recent_payments(db: AsyncSession, merchant_id: UUID) -> str:
    rows = (await db.execute(
        select(PaymentIntent)
        .where(PaymentIntent.user_id == merchant_id)
        .order_by(PaymentIntent.created_at.desc())
        .limit(5)
    )).scalars().all()
    if not rows:
        return "No payments yet. Share a checkout link to get started."

    lines = []
    paid_total = Decimal(0)
    for payment in rows:
        amount = Decimal(payment.amount_ngn or "0")
        if payment.status in ("funded", "claimed"):
            paid_total += amount
        label = payment.memo or payment.merchant_ref or "Payment"
        label = re.sub(r"\s+", " ", label).strip()[:45]
        lines.append(f"{_format_ngn(amount)} · {label} · {payment.status} · {_time_ago(payment.created_at)}")
    lines.append(f"Paid total: {_format_ngn(paid_total)}")
    return "Recent payments:\n" + "\n".join(lines)


def _format_token_amount(value: Decimal) -> str:
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rounded:,.2f}".rstrip("0").rstrip(".")


async def _live_rate_reply(parsed: ParsedMessage) -> str:
    try:
        rates = await get_rates()
        currency = parsed["rate_currency"].lower()
        rate = Decimal(str(rates[currency]))
        if rate <= 0:
            raise ValueError(f"Invalid {currency} rate")

        amount = parsed["rate_amount"]
        if amount is None:
            return (
                "*Live exchange rates*\n"
                f"*1 USDC ≈ {_format_ngn(rates['usdc'])}*\n"
                f"*1 SOL ≈ {_format_ngn(rates['sol'])}*"
            )

        if parsed["rate_amount_is_token"]:
            converted_ngn = amount * rate
            conversion = f"{_format_token_amount(amount)} {parsed['rate_currency']} ≈ {_format_ngn(converted_ngn)}"
        else:
            converted_token = amount / rate
            conversion = f"{_format_ngn(amount)} ≈ {_format_token_amount(converted_token)} {parsed['rate_currency']}"
        return (
            f"*Conversion*\n*{conversion}*\n"
            f"Rate: 1 {parsed['rate_currency']} = {_format_ngn(rate)}"
        )
    except Exception:
        logger.exception("WhatsApp live rate lookup failed")
        return "Live rates are unavailable right now. Please try again shortly."


async def _daily_summary(db: AsyncSession, merchant_id: UUID) -> str:
    local_now = datetime.now(ZoneInfo("Africa/Lagos"))
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = local_start.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = (local_start + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)
    rows = (
        await db.execute(
            select(PaymentIntent).where(
                PaymentIntent.user_id == merchant_id,
                PaymentIntent.created_at >= start_utc,
                PaymentIntent.created_at < end_utc,
            )
        )
    ).scalars().all()
    if not rows:
        return "No payment links yet today. Send `link 5000 for lunch` to create one."

    paid = [row for row in rows if row.status in ("funded", "claimed")]
    pending = [row for row in rows if row.status == "created"]
    paid_total = sum((Decimal(row.amount_ngn or "0") for row in paid), Decimal(0))
    pending_total = sum((Decimal(row.amount_ngn or "0") for row in pending), Decimal(0))
    dashboard_url = f"{settings.FRONTEND_URL.rstrip('/')}/payments"
    return (
        "*Today's summary*\n"
        f"*Paid:* {_format_ngn(paid_total)} ({len(paid)} payments)\n"
        f"*Pending:* {len(pending)} links ({_format_ngn(pending_total)})\n"
        f"Links created today: {len(rows)}\n"
        f"Dashboard: {dashboard_url}"
    )


async def _build_inbound_reply(
    db: AsyncSession,
    from_raw: str,
    body: str,
    button_id: str | None = None,
) -> str | None:
    try:
        try:
            phone = normalize_phone_number(f"+{from_raw.lstrip('+')}")
        except ValueError:
            logger.warning("Meta WhatsApp webhook included an invalid sender number: {}", from_raw)
            return None

        command = button_to_command(button_id) if button_id else None
        collection_reply = await handle_whatsapp_collection_message(
            db, phone=phone, body=body, button_id=button_id
        )
        if collection_reply is not None:
            return collection_reply
        if command == "cancel":
            await db.execute(select(WhatsAppSession).where(WhatsAppSession.phone_e164 == phone))
            existing = await db.get(WhatsAppSession, phone)
            if existing:
                await db.delete(existing)
                await db.commit()
            return "Cancelled. Nothing was changed."
        parsed = parse_message(command or body)
        parser_source = "regex"
        parser_model: str | None = None

        if parsed["intent"] == "link_code":
            result, display_name = await consume_link_code(
                db,
                code_value=parsed["code"] or "",
                phone_e164=phone,
            )
            if result == "linked":
                return f"Your WhatsApp is now linked to {display_name}. {MENU}"
            if result == "expired":
                return "That link code has expired. Generate a new code in Veil Settings → WhatsApp."
            if result == "used":
                return "That link code has already been used. Generate a new code in Veil Settings → WhatsApp."
            return "That link code is not valid. Check the code and try again."

        if parsed["intent"] == "login_code":
            result, signed_in_user = await verify_whatsapp_auth_challenge(
                db,
                code_value=parsed["code"] or "",
                phone_e164=phone,
            )
            if result == "verified" and signed_in_user is not None:
                return (
                    f"You're signed in to Veil ({mask_phone(phone)}). "
                    f"Return to your browser to continue. {MENU}"
                )
            if result == "expired":
                return "That sign-in code has expired. Request a new code on the Veil sign-in screen."
            if result == "used":
                return "That sign-in code has already been used. Request a new code on the Veil sign-in screen."
            return "That sign-in code is not valid. Check the code and try again."

        linked = (await db.execute(
            select(WhatsAppLink).where(WhatsAppLink.phone_e164 == phone)
        )).scalars().first()
        if not linked:
            setup_token = await create_setup_token(db, phone)
            setup_url = f"{settings.FRONTEND_URL.rstrip('/')}/settings?whatsapp_setup={setup_token}"
            return (
                "Hi, I'm Veil 👋\n\n"
                "You can already use Veil right here in WhatsApp:\n"
                "• Reply *sites* to browse sites and pay collections\n"
                "• Reply *subscribe <site-slug>* for new collection alerts\n"
                "• Reply *receipts* to view your payment receipts\n\n"
                "Want to accept payments as a merchant? Open this link to connect your Veil account:\n"
                f"{setup_url}"
            )

        user = await db.get(User, linked.merchant_id)
        if not user:
            return APOLOGY

        notify_reply = await handle_whatsapp_notify_command(
            db, user=user, raw_body=command or body, button_id=button_id
        )
        if notify_reply is not None:
            return notify_reply

        balance_reply = await handle_whatsapp_balance_command(
            db, user=user, raw_body=command or body
        )
        if balance_reply is not None:
            return balance_reply

        session = await db.get(WhatsAppSession, phone)
        now = datetime.now(timezone.utc)
        if session:
            session_updated = (
                session.updated_at.replace(tzinfo=timezone.utc)
                if session.updated_at.tzinfo is None
                else session.updated_at
            )
            if now - session_updated > timedelta(minutes=5):
                await db.delete(session)
                await db.commit()
                session = None

        raw_low = (body or "").strip().lower()
        if (
            (button_id == "change_payment" or raw_low == "change")
            and session
            and session.state == "awaiting_confirmation"
        ):
            session.state = "awaiting_amount"
            session.draft_amount_ngn = None
            session.updated_at = now
            db.add(session)
            await db.commit()
            return "No problem — how much in naira would you like to request? (e.g. `5000 for lunch`)"

        confirming_draft = bool(
            (button_id == "confirm_payment" or raw_low in {"confirm", "yes"})
            and session
            and session.state == "awaiting_confirmation"
        )
        if confirming_draft and session:
            parsed = parse_message(f"link {session.draft_amount_ngn or '0'}")
            parsed["memo"] = session.draft_memo
            parsed["receive_mode"] = session.draft_receive_mode
            parsed["crypto_only"] = session.draft_crypto_only

        awaiting_amount = bool(session and session.state == "awaiting_amount")
        needs_ai = parsed["intent"] == "fallback" or (
            parsed["intent"] == "create_link"
            and parsed["amount_ngn"] is None
            and parsed["amount_error"] is None
        )
        if needs_ai:
            if awaiting_amount:
                prefixed = parse_message(f"link {body}")
                if prefixed["amount_ngn"] is not None or prefixed["amount_error"] is not None:
                    parsed = prefixed
                    parser_source = "regex"
                    parser_model = None
            still_missing_amount = parsed["intent"] == "fallback" or (
                parsed["intent"] == "create_link"
                and parsed["amount_ngn"] is None
                and parsed["amount_error"] is None
            )
            if still_missing_amount:
                ai_parsed = await parse_message_with_gemini(
                    body,
                    awaiting_amount=awaiting_amount,
                )
                if ai_parsed["intent"] != "fallback" or parsed["intent"] == "fallback":
                    parsed = {
                        **ai_parsed,
                        "receive_mode": ai_parsed["receive_mode"] or parsed["receive_mode"],
                        "crypto_only": ai_parsed["crypto_only"] or parsed["crypto_only"],
                        "memo": ai_parsed["memo"] or (None if parsed["intent"] == "fallback" else parsed["memo"]),
                    }
                    parser_source = "gemini"
                    parser_model = (
                        settings.GEMINI_MODEL or "gemini-3.5-flash-lite"
                    ).strip() or None

        if parsed["intent"] == "menu":
            return MENU
        if parsed["intent"] == "recent_payments":
            return await _recent_payments(db, user.id)
        if parsed["intent"] == "rate":
            return await _live_rate_reply(parsed)
        if parsed["intent"] == "daily_summary":
            return await _daily_summary(db, user.id)
        if parsed["intent"] == "fallback" and not awaiting_amount:
            return f"I'm here to help with payments. {MENU}"

        if awaiting_amount and session is not None:
            if parsed["memo"] and session.draft_memo:
                parsed["memo"] = f"{session.draft_memo} {parsed['memo']}"
            elif session.draft_memo:
                parsed["memo"] = session.draft_memo

        if parsed["intent"] != "create_link" or parsed["amount_ngn"] is None:
            if session and session.state == "awaiting_amount":
                session.updated_at = now
                db.add(session)
                await db.commit()
                return "Please send an amount in naira, for example 5,000 or 5k."
            session = WhatsAppSession(
                phone_e164=phone,
                state="awaiting_amount",
                draft_memo=parsed["memo"],
                updated_at=now,
            )
            db.add(session)
            await db.commit()
            return "How much in naira?"

        if parsed["amount_error"] == "too_low":
            return "The minimum request is ₦100. Please send an amount of ₦100 or more."
        if parsed["amount_error"] == "too_high":
            return "The maximum request is ₦10,000,000. Please send a lower amount."

        guided_flow = session is not None or button_id in {"create_payment", "change_payment"}
        if guided_flow and not confirming_draft:
            if session:
                await db.delete(session)
            session = WhatsAppSession(
                phone_e164=phone,
                state="awaiting_confirmation",
                draft_amount_ngn=str(parsed["amount_ngn"]),
                draft_memo=parsed["memo"],
                draft_receive_mode=parsed["receive_mode"],
                draft_crypto_only=parsed["crypto_only"],
                expires_at=now + timedelta(minutes=10),
                updated_at=now,
            )
            db.add(session)
            await db.commit()
            review_text, _ = payment_review(_format_ngn(parsed["amount_ngn"]), parsed["memo"])
            return review_text

        is_non_wallet_user = user.address.startswith("whatsapp:")
        settlement_target = (
            SettlementTarget.CRYPTO.value
            if parsed["crypto_only"]
            else effective_settlement_target(user)
        )
        bank_account = None
        if settlement_target == "fiat":
            bank_account = (await db.execute(
                select(MerchantBankAccount)
                .where(MerchantBankAccount.user_id == user.id)
                .order_by(MerchantBankAccount.is_default.desc(), MerchantBankAccount.created_at.desc())
                .limit(1)
            )).scalars().first()
            if not bank_account:
                setup_bank_url = f"{settings.FRONTEND_URL.rstrip('/')}/settings#fiat-account-settings"
                return (
                    "Add a Nigerian bank account in Veil Settings first so your payments settle directly to NGN:\n"
                    f"{setup_bank_url}"
                )
            receive_mode = "public"
            settlement_target = "fiat"
            recipient_address = bank_account.solana_address
            bank_account_id = bank_account.id
            allow_fiat_checkout = (
                "fossapay" in settings.whatsapp_payment_methods
                and not parsed["crypto_only"]
            )
        else:
            receive_mode = parsed["receive_mode"] or (
                "private" if settings.WHATSAPP_PRIVATE_PAYMENTS else "public"
            )
            allow_fiat_checkout = (
                "fossapay" in settings.whatsapp_payment_methods
                and not parsed["crypto_only"]
                and receive_mode != "private"
            )
            recipient_address = user.address
            bank_account_id = None

        intent = await create_payment_intent(
            db=db,
            user_id=user.id,
            recipient_address=recipient_address,
            amount_ngn=parsed["amount_ngn"],
            merchant_ref=(parsed["memo"] or "WhatsApp payment")[:120],
            token="USDC",
            memo=parsed["memo"],
            source="whatsapp",
            receive_mode=receive_mode,
            allow_fiat_checkout=allow_fiat_checkout,
            settlement_target=settlement_target,
            bank_account_id=bank_account_id,
        )
        if session:
            await db.delete(session)
            await db.commit()

        await record_whatsapp_decision(
            db,
            intent=intent,
            message_text=body,
            parsed=parsed,
            parser_source=parser_source,
            parser_model=parser_model,
        )

        token, token_amount = _token_details(intent)
        checkout_url = f"{settings.FRONTEND_URL.rstrip('/')}/pay/{intent.id}"
        if is_non_wallet_user:
            payment_options = (
                "crypto or bank transfer (settles to NGN)"
                if allow_fiat_checkout
                else "crypto only (settles to NGN)"
            )
        elif receive_mode == "private":
            payment_options = "private USDC only"
        elif allow_fiat_checkout:
            payment_options = "USDC or bank transfer"
        else:
            payment_options = "USDC only"
        created_text, _ = payment_created(checkout_url, _format_ngn(parsed["amount_ngn"]))
        return created_text + f"\n\nApproximate settlement: {token_amount.normalize():f} {token}\nOptions: {payment_options}\nValid for 30 minutes."
    except Exception:
        logger.exception("WhatsApp message handling failed")
        try:
            await db.rollback()
        except Exception:
            logger.exception("Could not rollback failed WhatsApp transaction")
        return APOLOGY


async def _handle_inbound_message(
    db: AsyncSession,
    from_raw: str,
    body: str,
    message_id: str,
    button_id: str | None = None,
) -> str | None:
    message = await db.get(WhatsAppMessage, message_id)
    if message:
        if message.reply_text is not None:
            if message.replied_at is not None:
                logger.info("Ignoring duplicate Meta WhatsApp message {}", message_id)
                return None
            return message.reply_text or None

        received_at = message.received_at
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - received_at < timedelta(minutes=2):
            raise HTTPException(
                status_code=503,
                detail="WhatsApp message is still being processed",
            )
        message.received_at = datetime.now(timezone.utc)
        message.processing_at = datetime.now(timezone.utc)
        await db.commit()
    else:
        message = WhatsAppMessage(message_sid=message_id)
        message.processing_at = datetime.now(timezone.utc)
        db.add(message)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            message = await db.get(WhatsAppMessage, message_id)
            if not message or message.reply_text is None:
                raise HTTPException(
                    status_code=503,
                    detail="WhatsApp message is still being processed",
                )
            if message.replied_at is not None:
                return None
            return message.reply_text or None

    logger.info("Processing Meta WhatsApp message {}", message_id)
    reply_text = await _build_inbound_reply(db, from_raw, body, button_id)
    message = await db.get(WhatsAppMessage, message_id)
    if not message:
        raise RuntimeError("WhatsApp message record disappeared during processing")
    message.reply_text = str(reply_text) if reply_text else ""
    if not reply_text:
        message.replied_at = datetime.now(timezone.utc)
    await db.commit()
    return reply_text


@router.post("/webhook")
async def whatsapp_webhook(request: Request, db: AsyncSession = Depends(get_session)):
    """Receive Meta WhatsApp Cloud API webhooks and reply via Graph API."""
    app_secret = settings.WHATSAPP_APP_SECRET
    if not app_secret:
        logger.error("Meta WhatsApp webhook app secret is not configured")
        raise HTTPException(status_code=503, detail="WhatsApp webhook is not configured")

    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not _valid_meta_signature(raw_body, signature, app_secret):
        logger.warning("Meta WhatsApp webhook signature validation failed")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid webhook payload")
        logger.info("Received Meta WhatsApp webhook")

        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for status in value.get("statuses", []):
                    provider_id = str(status.get("id", "")).strip()
                    if provider_id:
                        outbound = (await db.execute(select(WhatsAppOutboundMessage).where(WhatsAppOutboundMessage.provider_message_id == provider_id))).scalars().first()
                        if outbound:
                            outbound.status = str(status.get("status", outbound.status))
                            outbound.error_json = json.dumps(status.get("errors")) if status.get("errors") else None
                            await db.commit()
                    if status.get("status") == "failed":
                        logger.error(
                            "WhatsApp delivery failed for {}: {}",
                            status.get("recipient_id"),
                            status.get("errors"),
                        )

                for msg in value.get("messages", []):
                    if msg.get("type") not in {"text", "interactive"}:
                        continue

                    from_raw = str(msg.get("from", "")).strip()
                    button_id = None
                    if msg.get("type") == "interactive":
                        interactive = msg.get("interactive", {})
                        reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                        button_id = str(reply.get("id", "")).strip() or None
                        body = str(reply.get("title", "")).strip()
                    else:
                        body = str(msg.get("text", {}).get("body", "")).strip()
                    message_id = str(msg.get("id", "")).strip()
                    if not from_raw or not message_id:
                        continue

                    reply_text = await _handle_inbound_message(
                        db=db,
                        from_raw=from_raw,
                        body=body,
                        message_id=message_id,
                        button_id=button_id,
                    )
                    if reply_text:
                        interactive_payload = getattr(reply_text, "interactive", None)
                        if interactive_payload is None:
                            if reply_text == MENU:
                                _, interactive_payload = home_message()
                            elif reply_text.startswith("Review payment link"):
                                interactive_payload = buttons(reply_text, [("confirm_payment", "Create link"), ("change_payment", "Change details"), ("cancel", "Cancel")])
                            elif reply_text.startswith("Your payment link is ready"):
                                interactive_payload = buttons(reply_text, [("create_payment", "Create another"), ("recent_payments", "View payments")])
                            elif "Reply *confirm* to get bank transfer" in reply_text:
                                interactive_payload = buttons(reply_text, [("confirm_collection", "Confirm & Pay"), ("cancel", "Cancel")])
                        idempotency_key = f"reply:{message_id}"
                        outbound = (await db.execute(select(WhatsAppOutboundMessage).where(WhatsAppOutboundMessage.idempotency_key == idempotency_key))).scalars().first()
                        if outbound is None:
                            outbound = WhatsAppOutboundMessage(
                                recipient_phone=from_raw,
                                message_type="interactive" if interactive_payload else "text",
                                idempotency_key=idempotency_key,
                                payload_json=json.dumps(interactive_payload or {"type": "text", "text": {"body": str(reply_text)}}, separators=(",", ":")),
                                status="sending",
                            )
                            db.add(outbound)
                            await db.commit()
                        try:
                            send_kwargs: dict[str, Any] = {"to_number": from_raw, "body": str(reply_text)}
                            if interactive_payload:
                                send_kwargs["message"] = interactive_payload
                            provider_id = await _send_whatsapp(**send_kwargs)
                            outbound.provider_message_id = provider_id if isinstance(provider_id, str) else None
                            outbound.status = "sent"
                            outbound.error_json = None
                        except Exception as exc:
                            outbound.status = "failed"
                            outbound.error_json = json.dumps({"error": str(exc)})
                            await db.commit()
                            raise
                        await db.commit()
                        message = await db.get(WhatsAppMessage, message_id)
                        if not message:
                            raise RuntimeError("WhatsApp message record disappeared after sending")
                        message.reply_message_id = outbound.provider_message_id
                        message.replied_at = datetime.now(timezone.utc)
                        await db.commit()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload") from exc
    except HTTPException:
        raise
    except Exception:
        logger.exception("Meta WhatsApp webhook processing failed")
        raise HTTPException(
            status_code=503,
            detail="WhatsApp webhook processing failed",
        )

    return {"status": "ok"}
