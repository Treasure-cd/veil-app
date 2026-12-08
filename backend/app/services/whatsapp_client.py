from decimal import Decimal
from typing import Any

import httpx
from loguru import logger

from core.config import settings

GRAPH_API_VERSION = "v26.0"


async def send_whatsapp(
    to_number: str,
    body: str | None = None,
    *,
    message: dict[str, Any] | None = None,
) -> str | None:
    if not settings.WHATSAPP_ACCESS_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError("Meta WhatsApp Cloud API credentials are not configured")

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "to": to_number.lstrip("+"),
    }
    if message is not None:
        payload.update(message)
    else:
        payload.update({"type": "text", "text": {"body": body or ""}})
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        provider_id = (resp.json().get("messages") or [{}])[0].get("id")
        logger.info("Sent WhatsApp message to {} ({})", to_number, provider_id)
        return provider_id


def buttons(body: str, options: list[tuple[str, str]], *, footer: str | None = None) -> dict[str, Any]:
    if not 1 <= len(options) <= 3:
        raise ValueError("WhatsApp reply buttons require 1 to 3 options")
    interactive: dict[str, Any] = {
        "type": "button",
        "body": {"text": body},
        "action": {"buttons": [{"type": "reply", "reply": {"id": key, "title": title}} for key, title in options]},
    }
    if footer:
        interactive["footer"] = {"text": footer}
    return {"type": "interactive", "interactive": interactive}


def list_message(body: str, button: str, rows: list[tuple[str, str, str]]) -> dict[str, Any]:
    if not 1 <= len(rows) <= 10:
        raise ValueError("WhatsApp lists require 1 to 10 rows")
    return {"type": "interactive", "interactive": {"type": "list", "body": {"text": body}, "action": {"button": button, "sections": [{"rows": [{"id": key, "title": title, "description": description} for key, title, description in rows]}]}}}


def template_message(name: str, language: str = "en_US", parameters: list[str] | None = None) -> dict[str, Any]:
    """Build an approved Meta template payload for proactive notifications."""
    components: list[dict[str, Any]] = []
    if parameters:
        components.append({"type": "body", "parameters": [{"type": "text", "text": value} for value in parameters]})
    return {"type": "template", "template": {"name": name, "language": {"code": language}, **({"components": components} if components else {})}}


def format_ngn(value: Decimal | str | None) -> str:
    amount = Decimal(str(value or 0))
    rounded = (
        amount.quantize(Decimal("1"))
        if amount == amount.to_integral()
        else amount.normalize()
    )
    return f"₦{rounded:,.2f}" if rounded != rounded.to_integral() else f"₦{rounded:,.0f}"
