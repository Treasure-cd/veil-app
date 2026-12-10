import html
import httpx
from loguru import logger

from core.config import settings

RESEND_API_URL = "https://api.resend.com/emails"


class EmailNotConfiguredError(RuntimeError):
    """Raised when Resend email delivery is requested without RESEND_API_KEY."""


class EmailDeliveryError(RuntimeError):
    """Raised when Resend rejects or fails to accept an email request."""


def is_email_configured() -> bool:
    return bool((settings.RESEND_API_KEY or "").strip())


def _plain_text_to_html(subject: str, text_body: str) -> str:
    escaped_subject = html.escape(subject)
    paragraphs = [
        f"<p style=\"margin:0 0 12px;line-height:1.55;color:#111827;\">{html.escape(line).replace(chr(10), '<br/>')}</p>"
        for line in text_body.strip().split("\n\n")
        if line.strip()
    ]
    body_html = "".join(paragraphs) or f"<p>{html.escape(text_body)}</p>"
    return (
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "background:#f9fafb;padding:24px;margin:0;\">"
        "<div style=\"max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;"
        "border-radius:12px;padding:24px;\">"
        "<div style=\"font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#6b7280;"
        "margin-bottom:8px;\">Veil</div>"
        f"<h2 style=\"margin:0 0 16px;font-size:18px;color:#0f172a;\">{escaped_subject}</h2>"
        f"{body_html}"
        "<hr style=\"border:none;border-top:1px solid #e5e7eb;margin:20px 0 12px;\"/>"
        "<p style=\"margin:0;font-size:12px;color:#6b7280;\">"
        "You can update your notification preferences anytime in Veil Settings."
        "</p></div></body></html>"
    )


async def send_email(
    to_email: str,
    subject: str,
    text_body: str,
    *,
    html_body: str | None = None,
) -> str | None:
    api_key = (settings.RESEND_API_KEY or "").strip()
    if not api_key:
        raise EmailNotConfiguredError("RESEND_API_KEY is not configured")

    recipient = (to_email or "").strip()
    if not recipient or "@" not in recipient:
        raise EmailDeliveryError("Invalid recipient email address")

    payload = {
        "from": settings.EMAIL_FROM,
        "to": [recipient],
        "subject": subject.strip()[:160] or "Notification from Veil",
        "text": text_body,
        "html": html_body or _plain_text_to_html(subject, text_body),
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(RESEND_API_URL, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise EmailDeliveryError(
                f"Resend API returned {resp.status_code}: {resp.text[:300]}"
            )
        provider_id = resp.json().get("id")
        logger.info("Sent email to {} ({})", recipient, provider_id)
        return provider_id
