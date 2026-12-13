"""Unified user notification dispatch, site subscriptions, and receipt alerts."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from loguru import logger
from sqlalchemy import delete, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import (
    SiteCategory,
    SiteCollection,
    SiteCollectionInvite,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
    SiteSubscription,
    SiteSubscriptionCategory,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.services.email_client import (
    EmailDeliveryError,
    EmailNotConfiguredError,
    send_email,
)
from app.services.whatsapp_client import buttons, format_ngn, send_whatsapp
from core.config import settings

VALID_NOTIFICATION_CHANNELS = ("whatsapp", "email", "both")
DEFAULT_NOTIFICATION_CHANNEL = "whatsapp"


def effective_notification_channel(user: User | None) -> str:
    if user is None:
        return DEFAULT_NOTIFICATION_CHANNEL
    channel = (getattr(user, "notification_channel", None) or "").strip().lower()
    if channel in VALID_NOTIFICATION_CHANNELS:
        return channel
    return DEFAULT_NOTIFICATION_CHANNEL


async def get_user_whatsapp_phone(db: AsyncSession, user_id: UUID) -> str | None:
    link = (
        await db.execute(
            select(WhatsAppLink).where(WhatsAppLink.merchant_id == user_id)
        )
    ).scalars().first()
    return link.phone_e164 if link else None


async def deliver_notification(
    db: AsyncSession,
    *,
    user: User | None = None,
    phone_e164: str | None = None,
    email: str | None = None,
    channel: str | None = None,
    subject: str,
    text_body: str,
    whatsapp_text: str | None = None,
    whatsapp_message: dict[str, Any] | None = None,
    whatsapp_sender: Any = None,
) -> dict[str, Any]:
    """Dispatch a notification via WhatsApp, Email, or Both based on user preference or override."""
    resolved_channel = (channel or effective_notification_channel(user)).strip().lower()
    if resolved_channel not in VALID_NOTIFICATION_CHANNELS:
        resolved_channel = DEFAULT_NOTIFICATION_CHANNEL

    resolved_phone = phone_e164
    if not resolved_phone and user is not None:
        resolved_phone = await get_user_whatsapp_phone(db, user.id)

    resolved_email = (email or (user.email if user is not None else None) or "").strip().lower() or None

    outcome: dict[str, Any] = {
        "channel": resolved_channel,
        "whatsapp": "skipped",
        "email": "skipped",
        "errors": [],
    }

    wants_whatsapp = resolved_channel in {"whatsapp", "both"}
    wants_email = resolved_channel in {"email", "both"}
    wa_send = whatsapp_sender or send_whatsapp

    if wants_whatsapp and resolved_phone:
        try:
            if whatsapp_message is not None:
                await wa_send(resolved_phone, message=whatsapp_message)
            else:
                await wa_send(resolved_phone, whatsapp_text or text_body)
            outcome["whatsapp"] = "sent"
        except Exception as exc:
            logger.warning("WhatsApp notification failed for {}: {}", resolved_phone, exc)
            outcome["whatsapp"] = "failed"
            outcome["errors"].append(f"whatsapp: {exc}")

    if wants_email and resolved_email:
        try:
            await send_email(resolved_email, subject=subject, text_body=text_body)
            outcome["email"] = "sent"
        except (EmailNotConfiguredError, EmailDeliveryError, Exception) as exc:
            logger.warning("Email notification failed for {}: {}", resolved_email, exc)
            outcome["email"] = "failed"
            outcome["errors"].append(f"email: {exc}")

    return outcome


async def _sync_subscription_categories(
    db: AsyncSession,
    *,
    site_id: UUID,
    subscription_id: UUID,
    category_ids: list[UUID],
) -> list[UUID]:
    """Replace the category preferences on a subscription with validated site categories."""
    unique_ids = list(dict.fromkeys(category_ids))
    valid_ids: list[UUID] = []
    if unique_ids:
        valid_rows = (
            await db.execute(
                select(SiteCategory.id).where(
                    SiteCategory.site_id == site_id,
                    SiteCategory.id.in_(unique_ids),
                )
            )
        ).scalars().all()
        valid_set = set(valid_rows)
        valid_ids = [cid for cid in unique_ids if cid in valid_set]

    await db.execute(
        delete(SiteSubscriptionCategory).where(
            SiteSubscriptionCategory.subscription_id == subscription_id
        )
    )
    now = utc_now()
    for cid in valid_ids:
        db.add(
            SiteSubscriptionCategory(
                subscription_id=subscription_id,
                category_id=cid,
                created_at=now,
            )
        )
    return valid_ids


async def get_subscription_categories_map(
    db: AsyncSession, subscription_ids: list[UUID]
) -> dict[UUID, list[SiteCategory]]:
    if not subscription_ids:
        return {}
    rows = (
        await db.execute(
            select(SiteSubscriptionCategory.subscription_id, SiteCategory)
            .join(SiteCategory, SiteCategory.id == SiteSubscriptionCategory.category_id)
            .where(SiteSubscriptionCategory.subscription_id.in_(subscription_ids))
            .order_by(SiteCategory.sort_order.asc(), SiteCategory.created_at.asc())
        )
    ).all()
    grouped: dict[UUID, list[SiteCategory]] = {sid: [] for sid in subscription_ids}
    for sub_id, category in rows:
        grouped.setdefault(sub_id, []).append(category)
    return grouped


async def get_user_subscribed_categories_for_site(
    db: AsyncSession,
    *,
    site_id: UUID,
    user: User | None = None,
    phone_e164: str | None = None,
    email: str | None = None,
) -> tuple[bool, list[SiteCategory]]:
    """Return (is_subscribed, subscribed_categories) for an actor on a site."""
    clean_email = (email or "").strip().lower() or None
    clean_phone = (phone_e164 or "").strip() or None
    if user is not None:
        if not clean_phone:
            clean_phone = await get_user_whatsapp_phone(db, user.id)
        if not clean_email and user.email:
            clean_email = user.email.strip().lower()

    conditions = []
    if user is not None:
        conditions.append(SiteSubscription.user_id == user.id)
    if clean_phone:
        conditions.append(SiteSubscription.phone_e164 == clean_phone)
    if clean_email:
        conditions.append(SiteSubscription.email == clean_email)
    if not conditions:
        return False, []

    subs = (
        await db.execute(
            select(SiteSubscription).where(
                SiteSubscription.site_id == site_id,
                SiteSubscription.is_active == True,  # noqa: E712
                or_(*conditions),
            )
        )
    ).scalars().all()
    if not subs:
        return False, []

    sub_ids = [s.id for s in subs]
    cat_map = await get_subscription_categories_map(db, sub_ids)
    seen: set[UUID] = set()
    categories: list[SiteCategory] = []
    for sid in sub_ids:
        for cat in cat_map.get(sid, []):
            if cat.id not in seen:
                seen.add(cat.id)
                categories.append(cat)
    return True, categories


async def subscribe_to_site(
    db: AsyncSession,
    *,
    site: Site,
    user: User | None = None,
    phone_e164: str | None = None,
    email: str | None = None,
    channel: str | None = None,
    category_ids: list[UUID] | None = None,
) -> tuple[SiteSubscription, bool]:
    """Idempotently subscribe a user, phone number, or email to a Site (optionally scoped to categories)."""
    clean_email = (email or "").strip().lower() or None
    clean_phone = (phone_e164 or "").strip() or None

    if user is not None:
        if not clean_phone:
            clean_phone = await get_user_whatsapp_phone(db, user.id)
        if not clean_email and user.email:
            clean_email = user.email.strip().lower()

    if channel and channel.strip().lower() in VALID_NOTIFICATION_CHANNELS:
        resolved_channel = channel.strip().lower()
    elif user is not None:
        resolved_channel = effective_notification_channel(user)
    elif clean_phone and clean_email:
        resolved_channel = "both"
    elif clean_phone:
        resolved_channel = "whatsapp"
    elif clean_email:
        resolved_channel = "email"
    else:
        resolved_channel = DEFAULT_NOTIFICATION_CHANNEL

    conditions = []
    if user is not None:
        conditions.append(SiteSubscription.user_id == user.id)
    if clean_phone:
        conditions.append(SiteSubscription.phone_e164 == clean_phone)
    if clean_email:
        conditions.append(SiteSubscription.email == clean_email)

    existing: SiteSubscription | None = None
    if conditions:
        existing = (
            await db.execute(
                select(SiteSubscription).where(
                    SiteSubscription.site_id == site.id,
                    or_(*conditions),
                )
            )
        ).scalars().first()

    now = utc_now()
    if existing is not None:
        was_inactive = not existing.is_active
        existing.is_active = True
        existing.channel = resolved_channel
        if user is not None and existing.user_id is None:
            existing.user_id = user.id
        if clean_phone and existing.phone_e164 is None:
            existing.phone_e164 = clean_phone
        if clean_email and existing.email is None:
            existing.email = clean_email
        existing.updated_at = now
        db.add(existing)
        if category_ids is not None:
            await _sync_subscription_categories(
                db,
                site_id=site.id,
                subscription_id=existing.id,
                category_ids=category_ids,
            )
        await db.commit()
        await db.refresh(existing)
        return existing, was_inactive

    sub = SiteSubscription(
        site_id=site.id,
        user_id=user.id if user is not None else None,
        phone_e164=clean_phone,
        email=clean_email,
        channel=resolved_channel,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(sub)
    await db.flush()
    if category_ids is not None:
        await _sync_subscription_categories(
            db,
            site_id=site.id,
            subscription_id=sub.id,
            category_ids=category_ids,
        )
    await db.commit()
    await db.refresh(sub)
    return sub, True


async def unsubscribe_from_site(
    db: AsyncSession,
    *,
    site: Site,
    user: User | None = None,
    phone_e164: str | None = None,
    email: str | None = None,
) -> bool:
    clean_email = (email or "").strip().lower() or None
    clean_phone = (phone_e164 or "").strip() or None

    if user is not None:
        if not clean_phone:
            clean_phone = await get_user_whatsapp_phone(db, user.id)
        if not clean_email and user.email:
            clean_email = user.email.strip().lower()

    conditions = []
    if user is not None:
        conditions.append(SiteSubscription.user_id == user.id)
    if clean_phone:
        conditions.append(SiteSubscription.phone_e164 == clean_phone)
    if clean_email:
        conditions.append(SiteSubscription.email == clean_email)

    if not conditions:
        return False

    rows = (
        await db.execute(
            select(SiteSubscription).where(
                SiteSubscription.site_id == site.id,
                SiteSubscription.is_active == True,  # noqa: E712
                or_(*conditions),
            )
        )
    ).scalars().all()

    if not rows:
        return False

    now = utc_now()
    for row in rows:
        row.is_active = False
        row.updated_at = now
        db.add(row)
    await db.commit()
    return True


async def is_subscribed_to_site(
    db: AsyncSession,
    *,
    site_id: UUID,
    user: User | None = None,
    phone_e164: str | None = None,
    email: str | None = None,
) -> bool:
    clean_email = (email or "").strip().lower() or None
    clean_phone = (phone_e164 or "").strip() or None
    if user is not None:
        if not clean_phone:
            clean_phone = await get_user_whatsapp_phone(db, user.id)
        if not clean_email and user.email:
            clean_email = user.email.strip().lower()

    conditions = []
    if user is not None:
        conditions.append(SiteSubscription.user_id == user.id)
    if clean_phone:
        conditions.append(SiteSubscription.phone_e164 == clean_phone)
    if clean_email:
        conditions.append(SiteSubscription.email == clean_email)
    if not conditions:
        return False

    existing = (
        await db.execute(
            select(SiteSubscription.id).where(
                SiteSubscription.site_id == site_id,
                SiteSubscription.is_active == True,  # noqa: E712
                or_(*conditions),
            )
        )
    ).first()
    return existing is not None


async def list_user_subscriptions(
    db: AsyncSession,
    *,
    user: User | None = None,
    phone_e164: str | None = None,
) -> list[tuple[SiteSubscription, Site]]:
    clean_phone = (phone_e164 or "").strip() or None
    conditions = []
    if user is not None:
        conditions.append(SiteSubscription.user_id == user.id)
        if not clean_phone:
            clean_phone = await get_user_whatsapp_phone(db, user.id)
        if user.email:
            conditions.append(SiteSubscription.email == user.email.strip().lower())
    if clean_phone:
        conditions.append(SiteSubscription.phone_e164 == clean_phone)

    if not conditions:
        return []

    rows = (
        await db.execute(
            select(SiteSubscription, Site)
            .join(Site, Site.id == SiteSubscription.site_id)
            .where(
                SiteSubscription.is_active == True,  # noqa: E712
                or_(*conditions),
            )
            .order_by(desc(SiteSubscription.updated_at))
        )
    ).all()

    seen_sites: set[UUID] = set()
    unique_rows: list[tuple[SiteSubscription, Site]] = []
    for sub, site in rows:
        if site.id in seen_sites:
            continue
        seen_sites.add(site.id)
        unique_rows.append((sub, site))
    return unique_rows


async def notify_site_subscribers_new_collection(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
) -> dict[str, int]:
    """Notify eligible active subscribers of a Site when a new PUBLIC collection is published.

    - Private collections never trigger public subscriber broadcasts.
    - If the collection belongs to a category (e.g. 200L), only subscribers who chose that
      category OR subscribed to all categories (no specific category filter) are notified.
    - If the collection has no category (General), all active site subscribers are notified.
    """
    stats = {"total": 0, "whatsapp_sent": 0, "email_sent": 0, "failed": 0}
    if getattr(collection, "visibility", "public") == "private":
        return stats
    try:
        subs = (
            await db.execute(
                select(SiteSubscription).where(
                    SiteSubscription.site_id == site.id,
                    SiteSubscription.is_active == True,  # noqa: E712
                )
            )
        ).scalars().all()
        if not subs:
            return stats

        category_name: str | None = None
        if collection.category_id is not None:
            cat = await db.get(SiteCategory, collection.category_id)
            category_name = cat.name if cat else None
            sub_ids = [s.id for s in subs]
            cat_links = (
                await db.execute(
                    select(
                        SiteSubscriptionCategory.subscription_id,
                        SiteSubscriptionCategory.category_id,
                    ).where(SiteSubscriptionCategory.subscription_id.in_(sub_ids))
                )
            ).all()
            cats_by_sub: dict[UUID, set[UUID]] = {}
            for sid, cid in cat_links:
                cats_by_sub.setdefault(sid, set()).add(cid)

            subs = [
                s
                for s in subs
                if (not cats_by_sub.get(s.id))
                or (collection.category_id in cats_by_sub.get(s.id, set()))
            ]
            if not subs:
                return stats

        user_ids = [s.user_id for s in subs if s.user_id is not None]
        users_by_id: dict[UUID, User] = {}
        phones_by_user: dict[UUID, str] = {}
        if user_ids:
            users = (
                await db.execute(select(User).where(User.id.in_(user_ids)))
            ).scalars().all()
            users_by_id = {u.id: u for u in users}
            links = (
                await db.execute(
                    select(WhatsAppLink).where(WhatsAppLink.merchant_id.in_(user_ids))
                )
            ).scalars().all()
            phones_by_user = {lnk.merchant_id: lnk.phone_e164 for lnk in links}

        checkout_url = f"{settings.FRONTEND_URL.rstrip('/')}/{site.slug}/collections/{collection.slug}"
        amount_fmt = format_ngn(collection.amount_ngn)
        desc_line = f"\n{collection.description.strip()[:220]}" if collection.description else ""
        cat_prefix = f"[{category_name}] " if category_name else ""
        cat_line_text = f"Category: {category_name}\n" if category_name else ""
        cat_line_wa = f"Category: *{category_name}*\n" if category_name else ""
        subject = f"New collection on {site.name}: {cat_prefix}{collection.name} ({amount_fmt})"
        text_body = (
            f"New collection from {site.name}\n\n"
            f"{cat_line_text}"
            f"{collection.name} — {amount_fmt}{desc_line}\n\n"
            f"Pay online: {checkout_url}\n"
            f"Or pay directly in WhatsApp by tapping Pay now below."
        )
        wa_body = (
            f"🔔 *New collection from {site.name}*\n\n"
            f"{cat_line_wa}"
            f"*{collection.name}*\n"
            f"Amount: *{amount_fmt}*{desc_line}\n\n"
            f"Tap *Pay now* to complete payment right here in WhatsApp."
        )[:980]
        wa_interactive = buttons(
            wa_body,
            [
                (f"pay_col:{collection.id}", "Pay now"),
                (f"view_site:{site.slug}", "View site"),
                (f"unsub_site:{site.id}", "Unsubscribe"),
            ],
            footer=f"Veil · {site.name}"[:60],
        )

        sent_phones: set[str] = set()
        sent_emails: set[str] = set()
        stats["total"] = len(subs)

        for sub in subs:
            user = users_by_id.get(sub.user_id) if sub.user_id else None
            # For authenticated users, always respect their current Settings preference.
            channel = effective_notification_channel(user) if user else (sub.channel or DEFAULT_NOTIFICATION_CHANNEL)
            phone = sub.phone_e164 or (phones_by_user.get(user.id) if user else None)
            email = (sub.email or (user.email if user else None) or "").strip().lower() or None

            if channel in {"whatsapp", "both"} and phone and phone not in sent_phones:
                sent_phones.add(phone)
                try:
                    await send_whatsapp(phone, message=wa_interactive)
                    stats["whatsapp_sent"] += 1
                except Exception as exc:
                    logger.warning("Subscriber WhatsApp alert failed for {}: {}", phone, exc)
                    stats["failed"] += 1

            if channel in {"email", "both"} and email and email not in sent_emails:
                sent_emails.add(email)
                try:
                    await send_email(email, subject=subject, text_body=text_body)
                    stats["email_sent"] += 1
                except (EmailNotConfiguredError, EmailDeliveryError, Exception) as exc:
                    logger.warning("Subscriber email alert failed for {}: {}", email, exc)
                    stats["failed"] += 1
    except Exception:
        logger.exception("Failed notifying subscribers for collection {}", collection.id)
    return stats


async def notify_private_collection_invites(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
    invites: list[SiteCollectionInvite],
) -> dict[str, int]:
    """Send personalized WhatsApp and/or email invitations for a private collection."""
    stats = {"total": 0, "whatsapp_sent": 0, "email_sent": 0, "failed": 0}
    active_invites = [inv for inv in invites if inv.status != "revoked"]
    if not active_invites:
        return stats

    try:
        user_ids = [inv.invitee_user_id for inv in active_invites if inv.invitee_user_id is not None]
        users_by_id: dict[UUID, User] = {}
        phones_by_user: dict[UUID, str] = {}
        if user_ids:
            users = (
                await db.execute(select(User).where(User.id.in_(user_ids)))
            ).scalars().all()
            users_by_id = {u.id: u for u in users}
            links = (
                await db.execute(
                    select(WhatsAppLink).where(WhatsAppLink.merchant_id.in_(user_ids))
                )
            ).scalars().all()
            phones_by_user = {lnk.merchant_id: lnk.phone_e164 for lnk in links}

        amount_fmt = format_ngn(collection.amount_ngn)
        desc_line = f"\n{collection.description.strip()[:220]}" if collection.description else ""
        action_hint = "fill the form and pay" if collection.form_fields else "complete payment"
        now = utc_now()
        stats["total"] = len(active_invites)

        for inv in active_invites:
            user = users_by_id.get(inv.invitee_user_id) if inv.invitee_user_id else None
            phone = inv.invitee_phone_e164 or (phones_by_user.get(user.id) if user else None)
            email = (inv.invitee_email or (user.email if user else None) or "").strip().lower() or None
            personal_url = (
                f"{settings.FRONTEND_URL.rstrip('/')}/{site.slug}/collections/{collection.slug}"
                f"?invite={inv.invite_token}"
            )
            greeting = f"Hi {inv.invitee_name},\n\n" if inv.invitee_name else ""
            subject = f"Private payment invite from {site.name}: {collection.name} ({amount_fmt})"
            text_body = (
                f"{greeting}"
                f"{site.name} invited you to a private collection on Veil.\n\n"
                f"Collection: {collection.name}\n"
                f"Amount: {amount_fmt}{desc_line}\n\n"
                f"Use your personal link to {action_hint}:\n{personal_url}"
            )
            wa_body = (
                f"🔒 *Private payment invite from {site.name}*\n\n"
                f"*{collection.name}*\n"
                f"Amount: *{amount_fmt}*{desc_line}\n\n"
                f"Tap *Pay now* to {action_hint} in WhatsApp, or open your personal link:\n{personal_url}"
            )[:980]
            wa_interactive = buttons(
                wa_body,
                [(f"pay_col:{collection.id}", "Pay now")],
                footer=f"Veil · Private invite · {site.name}"[:60],
            )

            delivered_any = False
            if phone:
                try:
                    await send_whatsapp(phone, message=wa_interactive)
                    stats["whatsapp_sent"] += 1
                    delivered_any = True
                except Exception as exc:
                    logger.warning("Private invite WhatsApp failed for {}: {}", phone, exc)
                    stats["failed"] += 1
            if email:
                try:
                    await send_email(email, subject=subject, text_body=text_body)
                    stats["email_sent"] += 1
                    delivered_any = True
                except (EmailNotConfiguredError, EmailDeliveryError, Exception) as exc:
                    logger.warning("Private invite email failed for {}: {}", email, exc)
                    stats["failed"] += 1

            if delivered_any:
                inv.notified_at = now
                inv.updated_at = now
                db.add(inv)
        await db.commit()
    except Exception:
        logger.exception("Failed sending private invites for collection {}", collection.id)
    return stats


async def notify_payer_collection_receipt(
    db: AsyncSession,
    *,
    intent: PaymentIntent,
    receipt: SiteCollectionReceipt | None = None,
) -> None:
    """Send verified collection payment receipt to the payer via their preferred channel."""
    if intent.site_collection_id is None or intent.status not in {"funded", "claimed"}:
        return
    try:
        collection = await db.get(SiteCollection, intent.site_collection_id)
        if collection is None:
            return
        site = await db.get(Site, collection.site_id)
        if site is None:
            return
        submission = (
            await db.execute(
                select(SiteCollectionSubmission).where(
                    SiteCollectionSubmission.payment_intent_id == intent.id
                )
            )
        ).scalars().first()
        if submission is not None:
            linked_invite = (
                await db.execute(
                    select(SiteCollectionInvite).where(
                        SiteCollectionInvite.submission_id == submission.id
                    )
                )
            ).scalars().first()
            if linked_invite is not None and linked_invite.status != "paid":
                linked_invite.status = "paid"
                linked_invite.paid_at = utc_now()
                linked_invite.updated_at = utc_now()
                db.add(linked_invite)
                await db.commit()
        if receipt is None:
            receipt = (
                await db.execute(
                    select(SiteCollectionReceipt).where(
                        SiteCollectionReceipt.payment_intent_id == intent.id
                    )
                )
            ).scalars().first()

        user = await db.get(User, submission.user_id) if submission and submission.user_id else None
        phone = (
            (submission.payer_phone_e164 if submission else None)
            or (receipt.payer_phone_e164 if receipt else None)
            or (await get_user_whatsapp_phone(db, user.id) if user else None)
        )
        email = (
            (submission.payer_email if submission else None)
            or (receipt.payer_email if receipt else None)
            or (user.email if user else None)
        )
        if not phone and not email:
            return

        amount_fmt = format_ngn(intent.amount_ngn or collection.amount_ngn)
        receipt_num = receipt.receipt_number if receipt else f"INT-{str(intent.id)[:8].upper()}"
        route = {
            "fossapay": "Bank transfer (FossaPay)",
            "paj": "Paj Cash",
            "crypto": "Solana crypto",
        }.get(intent.paid_via or "", "Verified checkout")

        subject = f"Payment receipt {receipt_num} — {site.name}"
        text_body = (
            f"Payment confirmed ✅\n\n"
            f"Site: {site.name}\n"
            f"Collection: {collection.name}\n"
            f"Amount: {amount_fmt}\n"
            f"Route: {route}\n"
            f"Receipt #: {receipt_num}\n\n"
            f"View all your receipts anytime on Veil: {settings.FRONTEND_URL.rstrip('/')}/my-collections"
        )

        wa_body = (
            f"✅ *Payment confirmed*\n\n"
            f"Site: *{site.name}*\n"
            f"Collection: *{collection.name}*\n"
            f"Amount: *{amount_fmt}*\n"
            f"Route: {route}\n"
            f"Receipt #: `{receipt_num}`"
        )

        already_sub = await is_subscribed_to_site(
            db, site_id=site.id, user=user, phone_e164=phone, email=email
        )
        wa_btns: list[tuple[str, str]] = [("my_receipts", "My receipts")]
        if not already_sub:
            wa_btns.append((f"sub_site:{site.id}", f"Follow {site.name[:13]}"[:20]))
        wa_btns.append((f"view_site:{site.slug}", "View site"))
        wa_interactive = buttons(wa_body, wa_btns[:3], footer="Veil · Official receipt")

        # If payer paid on WhatsApp and isn't a registered user, always send WhatsApp receipt;
        # otherwise honor their user preference (which defaults to WhatsApp).
        channel = (
            effective_notification_channel(user)
            if user is not None
            else ("whatsapp" if phone else "email")
        )
        await deliver_notification(
            db,
            user=user,
            phone_e164=phone,
            email=email,
            channel=channel,
            subject=subject,
            text_body=text_body,
            whatsapp_text=wa_body,
            whatsapp_message=wa_interactive,
        )
    except Exception:
        logger.exception("Failed sending payer receipt notification for intent {}", intent.id)
