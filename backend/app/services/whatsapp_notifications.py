from decimal import Decimal

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.services.email_client import EmailDeliveryError, EmailNotConfiguredError, send_email
from app.services.notifications import effective_notification_channel
from app.services.whatsapp_client import format_ngn, send_whatsapp, template_message
from core.config import settings


async def notify_merchant_payment_received(
    db: AsyncSession, intent: PaymentIntent
) -> None:
    try:
        user = await db.get(User, intent.user_id)
        channel = effective_notification_channel(user)

        token = "USDC" if intent.mint in settings.known_usdc_mints else "SOL"
        decimals = 6 if token == "USDC" else 9
        token_amount = Decimal(intent.amount_atomic) / (Decimal(10) ** decimals)
        display_token_amount = format(token_amount.normalize(), "f")
        header = "Payment claimed" if intent.status == "claimed" else "Payment received"
        lines = [
            header,
            f"{format_ngn(intent.amount_ngn)} (≈ {display_token_amount} {token})",
        ]
        reference = intent.memo or intent.merchant_ref
        if reference:
            lines.append(f"Reference: {reference}")
        lines.append(f"View payments: {settings.FRONTEND_URL.rstrip('/')}/payments")
        body = "\n".join(lines)

        if channel in {"whatsapp", "both"}:
            link = (
                await db.execute(
                    select(WhatsAppLink).where(WhatsAppLink.merchant_id == intent.user_id)
                )
            ).scalars().first()
            if link is not None:
                template_name = (settings.WHATSAPP_PAYMENT_RECEIVED_TEMPLATE or "").strip()
                if template_name:
                    await send_whatsapp(
                        link.phone_e164,
                        message=template_message(
                            template_name,
                            parameters=[format_ngn(intent.amount_ngn), reference or "Payment"],
                        ),
                    )
                else:
                    await send_whatsapp(link.phone_e164, body)

        if channel in {"email", "both"} and user is not None and user.email:
            try:
                await send_email(
                    user.email,
                    subject=f"{header}: {format_ngn(intent.amount_ngn)}",
                    text_body=body,
                )
            except (EmailNotConfiguredError, EmailDeliveryError) as exc:
                logger.warning("Email payment alert skipped/failed for {}: {}", user.email, exc)
    except Exception:
        logger.exception(
            "Failed to send payment alert for intent {}", intent.id
        )
