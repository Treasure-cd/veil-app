"""Tamper-evident provenance records for WhatsApp-created payment links.

These records deliberately stay inside Veil's own database. They do not depend on
Solana, Nirium, or any third-party verifier, but each record is signed with an
Ed25519 server key so support can detect edits to the stored decision fields.
"""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from loguru import logger
from nacl.signing import SigningKey, VerifyKey
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment import PaymentIntent
from app.models.whatsapp import WhatsAppDecisionRecord
from app.services.whatsapp_parser import ParsedMessage
from core.config import settings

_RECORD_VERSION = 1
_DEFAULT_KEY_INFO = b"veil-whatsapp-decision-record-v1"


def _decode_configured_key(raw: str) -> bytes:
    value = raw.strip()
    if len(value) == 64:
        try:
            return bytes.fromhex(value)
        except ValueError:
            pass
    padded = value + "=" * (-len(value) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception:
        decoded = base64.b64decode(padded.encode("ascii"))
    if len(decoded) != 32:
        raise ValueError("WHATSAPP_DECISION_RECORD_KEY must decode to 32 bytes")
    return decoded


def _signing_seed() -> bytes:
    configured = (settings.WHATSAPP_DECISION_RECORD_KEY or "").strip()
    if configured:
        return _decode_configured_key(configured)
    # Zero-config fallback so enabling the flag works in local/test environments.
    # Production deployments should set a dedicated key.
    return hmac.new(
        settings.JWT_SECRET.encode("utf-8"),
        _DEFAULT_KEY_INFO,
        hashlib.sha256,
    ).digest()


def _signing_key() -> SigningKey:
    return SigningKey(_signing_seed())


def _key_id(verify_key: VerifyKey) -> str:
    return hashlib.sha256(bytes(verify_key)).hexdigest()


def _decimal_text(value: Any) -> str | None:
    """Return one stable text representation for amounts and rates.

    ``Decimal("1500.0")``, ``Decimal("1500.00")``, and ``1500.0`` all become
    ``"1500"`` so a database round-trip cannot change the signed representation.
    """
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return str(value)
    if not number.is_finite():
        return str(value)
    return format(number.normalize(), "f")


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _parsed_fields(parsed: ParsedMessage) -> dict[str, Any]:
    return {
        "intent": parsed.get("intent"),
        "amountNgn": _decimal_text(parsed.get("amount_ngn")),
        "memo": parsed.get("memo"),
        "receiveMode": parsed.get("receive_mode"),
        "cryptoOnly": bool(parsed.get("crypto_only")),
        "amountError": parsed.get("amount_error"),
    }


def _canonical_payload(
    *,
    intent: PaymentIntent,
    parsed: ParsedMessage,
    parser_source: str,
    parser_model: str | None,
    message_sha256: str,
    message_length: int,
    recorded_at: datetime,
) -> dict[str, Any]:
    return {
        "version": _RECORD_VERSION,
        "paymentIntentId": str(intent.id),
        "merchantId": str(intent.user_id),
        "messageSha256": message_sha256,
        "messageLength": message_length,
        "parser": {
            "source": parser_source,
            "model": parser_model,
        },
        "parsed": _parsed_fields(parsed),
        "intent": {
            "amountNgn": _decimal_text(intent.amount_ngn),
            "rateNgnPerToken": _decimal_text(intent.rate_ngn_per_token),
            "mint": intent.mint,
            "memo": intent.memo,
            "receiveMode": intent.receive_mode,
            "settlementTarget": intent.settlement_target,
            "allowFiatCheckout": bool(intent.allow_fiat_checkout),
        },
        "recordedAt": recorded_at.astimezone(timezone.utc).isoformat(),
    }


def _sign(canonical_json: str) -> tuple[str, str]:
    key = _signing_key()
    signature = key.sign(canonical_json.encode("utf-8")).signature
    return (
        base64.b64encode(signature).decode("ascii"),
        _key_id(key.verify_key),
    )


async def record_whatsapp_decision(
    db: AsyncSession,
    *,
    intent: PaymentIntent,
    message_text: str,
    parsed: ParsedMessage,
    parser_source: str,
    parser_model: str | None = None,
) -> WhatsAppDecisionRecord | None:
    """Persist a signed record for a WhatsApp-created link when enabled.

    Failure to write the audit record must never block the checkout link, so
    errors are logged and reported as ``None``.
    """
    if not settings.WHATSAPP_DECISION_RECORDS_ENABLED:
        return None

    try:
        stored_text = (
            message_text if settings.WHATSAPP_DECISION_RECORDS_STORE_TEXT else None
        )
        # This is PII minimization, not cryptographic secrecy: a short message
        # like "5k" has low entropy and could be guessed from a plain hash.
        message_hash = hashlib.sha256(message_text.encode("utf-8")).hexdigest()
        recorded_at = datetime.now(timezone.utc)
        payload = _canonical_payload(
            intent=intent,
            parsed=parsed,
            parser_source=parser_source,
            parser_model=parser_model,
            message_sha256=message_hash,
            message_length=len(message_text),
            recorded_at=recorded_at,
        )
        canonical_json = _canonical_json(payload)
        signature, signing_key_id = _sign(canonical_json)
        record = WhatsAppDecisionRecord(
            payment_intent_id=intent.id,
            message_sha256=message_hash,
            message_text=stored_text,
            parser_source=parser_source,
            parser_model=parser_model,
            parsed_json=_canonical_json(payload["parsed"]),
            rate_ngn_per_token=_decimal_text(intent.rate_ngn_per_token),
            signature=signature,
            signing_key_id=signing_key_id,
            canonical_json=canonical_json,
            created_at=recorded_at.replace(tzinfo=None),
        )
        db.add(record)
        await db.commit()
        await db.refresh(record)
        return record
    except Exception:
        logger.exception(
            "Could not write WhatsApp decision record for intent {}", intent.id
        )
        try:
            await db.rollback()
        except Exception:
            logger.exception("Could not rollback failed decision-record write")
        return None


def _signature_status(record: WhatsAppDecisionRecord) -> str:
    try:
        key = _signing_key()
    except Exception:
        return "unknown_key"
    if record.signing_key_id != _key_id(key.verify_key):
        return "unknown_key"
    try:
        signature = base64.b64decode(record.signature.encode("ascii"))
        key.verify_key.verify(record.canonical_json.encode("utf-8"), signature)
        payload = json.loads(record.canonical_json)
        stored_parsed = json.loads(record.parsed_json)
    except Exception:
        return "invalid"

    if _canonical_json(payload) != record.canonical_json:
        return "invalid"

    # The row columns are indexes/copies; the canonical payload is what was
    # signed. Flag any disagreement so edited columns cannot ride on a valid
    # signature.
    if payload.get("paymentIntentId") != str(record.payment_intent_id):
        return "invalid"
    if payload.get("messageSha256") != record.message_sha256:
        return "invalid"
    if payload.get("parser", {}).get("source") != record.parser_source:
        return "invalid"
    if payload.get("parser", {}).get("model") != record.parser_model:
        return "invalid"
    if payload.get("parsed") != stored_parsed:
        return "invalid"
    if payload.get("intent", {}).get("rateNgnPerToken") != record.rate_ngn_per_token:
        return "invalid"
    if record.message_text is not None:
        if (
            hashlib.sha256(record.message_text.encode("utf-8")).hexdigest()
            != record.message_sha256
        ):
            return "invalid"
    return "valid"


def format_decision_record(record: WhatsAppDecisionRecord) -> dict[str, Any]:
    """Serialize a decision record for the support/admin flow detail."""
    try:
        payload = json.loads(record.canonical_json)
    except Exception:
        payload = {}
    parsed = payload.get("parsed")
    if not isinstance(parsed, dict):
        try:
            parsed = json.loads(record.parsed_json)
        except Exception:
            parsed = {"raw": record.parsed_json}
    parser = payload.get("parser") if isinstance(payload.get("parser"), dict) else {}
    intent = payload.get("intent") if isinstance(payload.get("intent"), dict) else {}
    recorded_at = payload.get("recordedAt")
    if isinstance(recorded_at, str):
        recorded_at = recorded_at.replace("+00:00", "Z")
    return {
        "id": str(record.id),
        "paymentIntentId": payload.get("paymentIntentId") or str(record.payment_intent_id),
        "messageSha256": payload.get("messageSha256") or record.message_sha256,
        "messageTextStored": record.message_text is not None,
        "messageText": record.message_text,
        "parserSource": parser.get("source") or record.parser_source,
        "parserModel": parser.get("model") if "model" in parser else record.parser_model,
        "parsed": parsed,
        "rateNgnPerToken": intent.get("rateNgnPerToken") or record.rate_ngn_per_token,
        "signature": record.signature,
        "signingKeyId": record.signing_key_id,
        "signatureStatus": _signature_status(record),
        "createdAt": recorded_at,
    }
