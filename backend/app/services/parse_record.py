"""How a WhatsApp message became a payment link, recorded next to the intent.

The payment intent keeps the result (amount, memo, rate). This keeps how it was
reached: a hash of the original message, which parser produced the amount (regex
or Gemini, and the model), the parsed fields and the rate used. Support can then
answer "I wrote 1.5k, not 15k" with one lookup in the admin trace for that intent.

Stored as a `whatsapp_parse_recorded` trace event, so no new table: the record, its
sha-256 and the message text stay in Veil's own database.

Optional, off unless NIRIUM_AUDIT_URL is set: the record's sha-256 (only the hash,
never the message, the amount or the record) is anchored through Nirium Audit Trail.
That gives a timestamp outside Veil's database, so Veil can show a merchant that the
record existed unchanged when the link was created. Free during beta.
"""

import hashlib
import json
from typing import Any, Mapping

import httpx
from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment import PaymentIntent
from app.services.trace import record_trace_event
from core.config import settings

PARSE_RECORD_TYPE = "veil-whatsapp-parse-v1"
NIRIUM_TIMEOUT_SECONDS = 3.0


def canonical_json(value: Any) -> str:
    """Sorted keys, no whitespace, UTF-8: the bytes the hash is taken over."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_parse_record(
    *,
    intent: PaymentIntent,
    message: str,
    parsed: Mapping[str, Any],
    parsed_by: str,
    model: str | None,
) -> dict[str, Any]:
    """The record for one link created from WhatsApp. The message itself is not in
    it, only its hash, so the record can be shared without the text."""
    return {
        "type": PARSE_RECORD_TYPE,
        "intentId": str(intent.id),
        "messageSha256": sha256_hex(message),
        "parsedBy": parsed_by,
        "model": model if parsed_by == "gemini" else None,
        "parsed": {
            "amountNgn": str(parsed.get("amount_ngn")),
            "memo": parsed.get("memo"),
            "receiveMode": parsed.get("receive_mode"),
            "cryptoOnly": bool(parsed.get("crypto_only")),
        },
        "amountAtomic": str(intent.amount_atomic),
        "rateNgnPerToken": str(intent.rate_ngn_per_token),
        "mint": str(intent.mint),
    }


async def anchor_with_nirium(record_sha256: str) -> str | None:
    """Anchors only the hash. Never raises: a failure must not block the link."""
    base = (settings.NIRIUM_AUDIT_URL or "").strip().rstrip("/")
    if not base:
        return None
    try:
        async with httpx.AsyncClient(timeout=NIRIUM_TIMEOUT_SECONDS) as client:
            res = await client.post(
                f"{base}/api/audit/log",
                json={"hash": record_sha256, "tag": "veil-whatsapp-parse"},
            )
        body = res.json()
        if res.status_code >= 300 or body.get("content_sha256") != record_sha256 or not body.get("cid"):
            logger.warning("Nirium did not anchor parse record {}: {}", record_sha256, body.get("error", res.status_code))
            return None
        return str(body["cid"])
    except Exception as exc:  # network, timeout, bad JSON
        logger.warning("Nirium anchor failed for parse record {}: {}", record_sha256, exc)
        return None


async def record_whatsapp_parse(
    db: AsyncSession,
    *,
    intent: PaymentIntent,
    message: str,
    parsed: Mapping[str, Any],
    parsed_by: str,
    model: str | None,
) -> dict[str, Any]:
    """Builds, hashes, optionally anchors and stores the parse record. Returns the
    trace details. Never raises into the WhatsApp reply path."""
    record = build_parse_record(intent=intent, message=message, parsed=parsed, parsed_by=parsed_by, model=model)
    record_sha = sha256_hex(canonical_json(record))
    cid = await anchor_with_nirium(record_sha)
    details: dict[str, Any] = {
        "record": record,
        "recordSha256": record_sha,
        "message": message[:1000],
    }
    if cid:
        details["niriumCid"] = cid
        details["verifyUrl"] = f"https://nirium.xyz/verify?cid={cid}"
    try:
        await record_trace_event(
            db,
            source="whatsapp",
            event_type="whatsapp_parse_recorded",
            summary=f"Link amount read by {parsed_by}{' (' + model + ')' if parsed_by == 'gemini' and model else ''}",
            status="info",
            payment_intent_id=intent.id,
            details=details,
            commit=True,
        )
    except Exception as exc:
        logger.warning("Failed to store parse record for intent {}: {}", intent.id, exc)
    return details
