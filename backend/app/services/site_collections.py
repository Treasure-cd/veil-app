import hmac
import json
import re
import secrets
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from solders.pubkey import Pubkey
from sqlalchemy import asc, delete, desc, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import (
    SiteCategory,
    SiteCollection,
    SiteCollectionInvite,
    SiteCollectionSubmission,
    SiteMembership,
    SiteSubscriptionCategory,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.services.phone_numbers import normalize_phone_number

MAX_FORM_FIELDS = 20
MAX_OPTIONS = 30
MAX_RESPONSE_BYTES = 16 * 1024
FIELD_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,39}\Z")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+\Z")
FIELD_TYPES = frozenset({"text", "email", "number", "select", "checkbox"})
VALID_VISIBILITIES = frozenset({"public", "private"})
VALID_ACCESS_MODES = frozenset({"public", "restricted", "link"})


def generate_access_token() -> str:
    return secrets.token_urlsafe(24)


def normalize_visibility_and_access(
    visibility: str | None,
    access_mode: str | None,
) -> tuple[str, str]:
    vis = (visibility or "public").strip().lower()
    if vis not in VALID_VISIBILITIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Visibility must be public or private.",
        )
    if vis == "public":
        return "public", "public"
    mode = (access_mode or "restricted").strip().lower()
    if mode not in {"restricted", "link"}:
        mode = "restricted"
    return "private", mode


def normalize_collection_slug(value: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", value.strip())
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:48].rstrip("-")
    if not slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a collection name that can be used as a URL.",
        )
    return slug


def normalize_category_slug(value: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", value.strip())
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:60].rstrip("-")
    if not slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a category name with letters or numbers.",
        )
    return slug


def validate_form_fields(fields: Any) -> list[dict[str, Any]]:
    if not isinstance(fields, list) or len(fields) > MAX_FORM_FIELDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A collection form can contain at most {MAX_FORM_FIELDS} fields.",
        )

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for field in fields:
        if not isinstance(field, dict) or set(field) - {
            "id", "label", "type", "required", "options"
        }:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The collection form contains an invalid field.",
            )
        field_id = field.get("id")
        label = field.get("label")
        field_type = field.get("type")
        required = field.get("required", False)
        options = field.get("options", [])
        if (
            not isinstance(field_id, str)
            or not FIELD_ID_PATTERN.fullmatch(field_id)
            or field_id in seen_ids
            or not isinstance(label, str)
            or not label.strip()
            or len(label.strip()) > 80
            or not isinstance(field_type, str)
            or field_type not in FIELD_TYPES
            or type(required) is not bool
            or not isinstance(options, list)
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The collection form contains an invalid field.",
            )
        if field_type == "select":
            normalized_options = [
                option.strip()
                for option in options
                if isinstance(option, str) and option.strip()
            ]
            if (
                len(normalized_options) != len(options)
                or not normalized_options
                or len(normalized_options) > MAX_OPTIONS
                or any(len(option) > 100 for option in normalized_options)
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Select fields must have between 1 and 30 valid options.",
                )
        elif options:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only select fields can define options.",
            )
        else:
            normalized_options = []

        seen_ids.add(field_id)
        validated.append(
            {
                "id": field_id,
                "label": label.strip(),
                "type": field_type,
                "required": required,
                "options": normalized_options,
            }
        )
    return validated


def validate_form_responses(
    fields: list[dict[str, Any]], values: Any
) -> dict[str, Any]:
    if not isinstance(values, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Form responses must be an object.",
        )

    allowed_ids = {field["id"] for field in fields}
    if set(values) - allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The form contains an unrecognized field.",
        )

    validated: dict[str, Any] = {}
    for field in fields:
        field_id = field["id"]
        value = values.get(field_id)
        field_type = field["type"]
        if value is None or value == "":
            if field["required"]:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} is required.",
                )
            continue

        if field_type == "checkbox":
            if type(value) is not bool or (field["required"] and not value):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be checked.",
                )
            validated[field_id] = value
            continue

        if not isinstance(value, str) or len(value) > 500:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} must be text of at most 500 characters.",
            )
        value = value.strip()
        if not value and field["required"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} is required.",
            )
        if not value:
            continue
        if field_type == "email" and not EMAIL_PATTERN.fullmatch(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} must be a valid email address.",
            )
        if field_type == "number":
            try:
                number = Decimal(value)
            except InvalidOperation as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be a number.",
                ) from exc
            if not number.is_finite():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be a finite number.",
                )
        if field_type == "select" and value not in field["options"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} has an invalid selection.",
            )
        validated[field_id] = value

    if len(json.dumps(validated, ensure_ascii=False).encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The submitted form is too large.",
        )
    return validated


# --- Site Categories ---


async def list_site_categories(
    db: AsyncSession, site_id: UUID
) -> list[SiteCategory]:
    result = await db.execute(
        select(SiteCategory)
        .where(SiteCategory.site_id == site_id)
        .order_by(asc(SiteCategory.sort_order), asc(SiteCategory.created_at))
    )
    return list(result.scalars().all())


async def get_site_category(
    db: AsyncSession, site_id: UUID, category_id: UUID
) -> SiteCategory:
    category = (
        await db.execute(
            select(SiteCategory).where(
                SiteCategory.id == category_id,
                SiteCategory.site_id == site_id,
            )
        )
    ).scalars().first()
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found for this site.")
    return category


async def create_site_category(
    db: AsyncSession,
    site: Site,
    *,
    name: str,
    description: str | None = None,
    sort_order: int = 0,
) -> SiteCategory:
    clean_name = name.strip()
    if not clean_name or len(clean_name) > 60:
        raise HTTPException(
            status_code=422,
            detail="Category names must be between 1 and 60 characters.",
        )
    clean_desc = (description or "").strip()[:200] or None
    category = SiteCategory(
        site_id=site.id,
        name=clean_name,
        slug=normalize_category_slug(clean_name),
        description=clean_desc,
        sort_order=sort_order,
    )
    db.add(category)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A category with that name already exists for this site.",
        ) from exc
    await db.refresh(category)
    return category


async def update_site_category(
    db: AsyncSession,
    site: Site,
    category_id: UUID,
    *,
    name: str | None = None,
    description: str | None = None,
    sort_order: int | None = None,
) -> SiteCategory:
    category = await get_site_category(db, site.id, category_id)
    if name is not None:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 60:
            raise HTTPException(
                status_code=422,
                detail="Category names must be between 1 and 60 characters.",
            )
        category.name = clean_name
        category.slug = normalize_category_slug(clean_name)
    if description is not None:
        category.description = description.strip()[:200] or None
    if sort_order is not None:
        category.sort_order = sort_order
    category.updated_at = utc_now()
    db.add(category)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A category with that name already exists for this site.",
        ) from exc
    await db.refresh(category)
    return category


async def delete_site_category(
    db: AsyncSession, site: Site, category_id: UUID
) -> None:
    category = await get_site_category(db, site.id, category_id)
    # Safely clear category reference on collections and remove subscription category links.
    cols = (
        await db.execute(
            select(SiteCollection).where(
                SiteCollection.site_id == site.id,
                SiteCollection.category_id == category.id,
            )
        )
    ).scalars().all()
    now = utc_now()
    for col in cols:
        col.category_id = None
        col.updated_at = now
        db.add(col)
    await db.execute(
        delete(SiteSubscriptionCategory).where(
            SiteSubscriptionCategory.category_id == category.id
        )
    )
    await db.delete(category)
    await db.commit()


# --- Site Collections ---


async def list_site_collections(
    db: AsyncSession, site: Site
) -> list[SiteCollection]:
    result = await db.execute(
        select(SiteCollection)
        .where(SiteCollection.site_id == site.id)
        .order_by(desc(SiteCollection.created_at))
    )
    return list(result.scalars().all())


async def get_owned_collection(
    db: AsyncSession, site: Site, collection_id: UUID
) -> SiteCollection:
    result = await db.execute(
        select(SiteCollection).where(
            SiteCollection.id == collection_id,
            SiteCollection.site_id == site.id,
        )
    )
    collection = result.scalars().first()
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return collection


async def create_collection(
    db: AsyncSession,
    site: Site,
    *,
    name: str,
    slug: str,
    description: str | None,
    amount_ngn: int,
    form_fields: Any,
    fee_bearer: str = "customer",
    historical_teller_enabled: bool = False,
    category_id: UUID | None = None,
    visibility: str = "public",
    access_mode: str | None = None,
) -> SiteCollection:
    normalized_name = name.strip()
    if not normalized_name or len(normalized_name) > 80:
        raise HTTPException(
            status_code=422,
            detail="Collection names must be between 1 and 80 characters.",
        )
    if amount_ngn < 1:
        raise HTTPException(status_code=422, detail="The amount must be at least ₦1.")
    if category_id is not None:
        await get_site_category(db, site.id, category_id)
    vis, mode = normalize_visibility_and_access(visibility, access_mode)
    normalized_description = description.strip() if description else None
    collection = SiteCollection(
        site_id=site.id,
        category_id=category_id,
        name=normalized_name,
        slug=normalize_collection_slug(slug),
        description=normalized_description or None,
        amount_ngn=amount_ngn,
        fee_bearer=fee_bearer,
        historical_teller_enabled=historical_teller_enabled,
        visibility=vis,
        access_mode=mode,
        share_token=generate_access_token() if vis == "private" else None,
        form_fields=validate_form_fields(form_fields),
    )
    db.add(collection)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A collection with that URL already exists for this site.",
        ) from exc
    await db.refresh(collection)
    return collection


_UNSET = object()


async def update_collection(
    db: AsyncSession,
    site: Site,
    collection: SiteCollection,
    *,
    name: str | None = None,
    slug: str | None = None,
    description: str | None = None,
    amount_ngn: int | None = None,
    form_fields: Any | None = None,
    fee_bearer: str | None = None,
    historical_teller_enabled: bool | None = None,
    category_id: Any = _UNSET,
    visibility: str | None = None,
    access_mode: str | None = None,
) -> SiteCollection:
    if name is not None:
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > 80:
            raise HTTPException(
                status_code=422,
                detail="Collection names must be between 1 and 80 characters.",
            )
        collection.name = normalized_name
    if slug is not None:
        collection.slug = normalize_collection_slug(slug)
    if description is not None:
        collection.description = description.strip() or None
    if amount_ngn is not None:
        if amount_ngn < 1:
            raise HTTPException(status_code=422, detail="The amount must be at least ₦1.")
        collection.amount_ngn = amount_ngn
    if form_fields is not None:
        collection.form_fields = validate_form_fields(form_fields)
    if fee_bearer is not None:
        if fee_bearer not in {"customer", "merchant"}:
            raise HTTPException(status_code=422, detail="Fee bearer must be customer or merchant.")
        collection.fee_bearer = fee_bearer
    if historical_teller_enabled is not None:
        collection.historical_teller_enabled = historical_teller_enabled
    if category_id is not _UNSET:
        if category_id is not None:
            await get_site_category(db, site.id, category_id)
        collection.category_id = category_id
    if visibility is not None or access_mode is not None:
        target_vis = visibility if visibility is not None else collection.visibility
        target_mode = access_mode if access_mode is not None else collection.access_mode
        vis, mode = normalize_visibility_and_access(target_vis, target_mode)
        collection.visibility = vis
        collection.access_mode = mode
        if vis == "private" and not collection.share_token:
            collection.share_token = generate_access_token()
    collection.updated_at = utc_now()
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A collection with that URL already exists for this site.",
        ) from exc
    await db.refresh(collection)
    return collection


async def rotate_collection_share_token(
    db: AsyncSession, collection: SiteCollection
) -> SiteCollection:
    collection.share_token = generate_access_token()
    collection.updated_at = utc_now()
    db.add(collection)
    await db.commit()
    await db.refresh(collection)
    return collection


async def set_collection_published(
    db: AsyncSession, site: Site, collection: SiteCollection, published: bool
) -> SiteCollection:
    if published and (
        site.fossapay_setup_status != "ready" or not site.fossapay_split_code
    ):
        raise HTTPException(
            status_code=409,
            detail="Set up the site's FossaPay wallet before publishing collections.",
        )
    now = utc_now()
    collection.status = "published" if published else "draft"
    collection.published_at = now if published else None
    collection.updated_at = now
    await db.commit()
    await db.refresh(collection)
    return collection


async def get_public_collection(
    db: AsyncSession, site_slug: str, collection_slug: str
) -> tuple[Site, SiteCollection]:
    result = await db.execute(
        select(Site, SiteCollection)
        .join(SiteCollection, SiteCollection.site_id == Site.id)
        .where(
            Site.slug == site_slug,
            SiteCollection.slug == collection_slug,
            SiteCollection.status == "published",
            Site.fossapay_setup_status == "ready",
        )
    )
    match = result.first()
    if match is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return match[0], match[1]


# --- Private Collection Invites & Access Control ---


def parse_invite_recipient(raw: str) -> dict[str, str | None]:
    """Classify a single invitee identifier into email, E.164 phone, or Solana wallet."""
    cleaned = (raw or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=422,
            detail="Enter at least one email address, phone number, or wallet address.",
        )
    if "@" in cleaned:
        lowered = cleaned.lower()
        if not EMAIL_PATTERN.fullmatch(lowered):
            raise HTTPException(
                status_code=422,
                detail=f"'{cleaned}' is not a valid email address.",
            )
        return {"email": lowered, "phone_e164": None, "wallet": None}

    # Check if it looks like a phone number (digits with optional leading + / spaces / hyphens)
    compact = re.sub(r"[\s\-()]+", "", cleaned)
    if re.fullmatch(r"\+?\d{7,15}", compact):
        try:
            normalized = normalize_phone_number(
                compact if compact.startswith("+") else f"+{compact}"
            )
            return {"email": None, "phone_e164": normalized, "wallet": None}
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"'{cleaned}' is not a valid phone number. Include country code (e.g. +2348012345678).",
            ) from exc

    # Otherwise check if it's a valid Solana wallet address
    try:
        Pubkey.from_string(cleaned)
        return {"email": None, "phone_e164": None, "wallet": cleaned}
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"'{cleaned}' must be a valid email address, phone number (with country code), or Solana wallet address.",
        ) from exc


async def _resolve_user_for_recipient(
    db: AsyncSession,
    *,
    email: str | None,
    phone_e164: str | None,
    wallet: str | None,
) -> User | None:
    if email:
        user = (
            await db.execute(select(User).where(User.email == email.lower()))
        ).scalars().first()
        if user is not None:
            return user
    if phone_e164:
        link = (
            await db.execute(
                select(WhatsAppLink).where(WhatsAppLink.phone_e164 == phone_e164)
            )
        ).scalars().first()
        if link is not None:
            user = await db.get(User, link.merchant_id)
            if user is not None:
                return user
    if wallet:
        user = (
            await db.execute(select(User).where(User.address == wallet))
        ).scalars().first()
        if user is not None:
            return user
    return None


async def create_or_update_collection_invites(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
    actor: User,
    recipients: list[dict[str, str | None]],
) -> list[SiteCollectionInvite]:
    """Create or re-activate private collection invitations idempotently."""
    now = utc_now()
    created_or_updated: list[SiteCollectionInvite] = []

    for item in recipients:
        email = (item.get("email") or "").strip().lower() or None
        phone_e164 = (item.get("phone_e164") or "").strip() or None
        wallet = (item.get("wallet") or "").strip() or None
        name = (item.get("name") or "").strip()[:120] or None

        if not email and not phone_e164 and not wallet:
            continue

        matched_user = await _resolve_user_for_recipient(
            db, email=email, phone_e164=phone_e164, wallet=wallet
        )

        # If matched user has additional contact info and invite only specified one, keep explicit fields
        conditions = []
        if email:
            conditions.append(SiteCollectionInvite.invitee_email == email)
        if phone_e164:
            conditions.append(SiteCollectionInvite.invitee_phone_e164 == phone_e164)
        if wallet:
            conditions.append(SiteCollectionInvite.invitee_wallet == wallet)
        if matched_user is not None:
            conditions.append(SiteCollectionInvite.invitee_user_id == matched_user.id)

        existing = (
            await db.execute(
                select(SiteCollectionInvite).where(
                    SiteCollectionInvite.collection_id == collection.id,
                    or_(*conditions),
                )
            )
        ).scalars().first()

        if existing is not None:
            if existing.status == "revoked":
                existing.status = "invited"
                existing.invite_token = generate_access_token()
                existing.notified_at = None
            if name and not existing.invitee_name:
                existing.invitee_name = name
            if email and not existing.invitee_email:
                existing.invitee_email = email
            if phone_e164 and not existing.invitee_phone_e164:
                existing.invitee_phone_e164 = phone_e164
            if wallet and not existing.invitee_wallet:
                existing.invitee_wallet = wallet
            if matched_user is not None and existing.invitee_user_id is None:
                existing.invitee_user_id = matched_user.id
            existing.updated_at = now
            db.add(existing)
            created_or_updated.append(existing)
        else:
            invite = SiteCollectionInvite(
                collection_id=collection.id,
                site_id=site.id,
                invited_by_user_id=actor.id,
                invitee_user_id=matched_user.id if matched_user else None,
                invitee_name=name,
                invitee_email=email,
                invitee_phone_e164=phone_e164,
                invitee_wallet=wallet,
                invite_token=generate_access_token(),
                status="invited",
                created_at=now,
                updated_at=now,
            )
            db.add(invite)
            created_or_updated.append(invite)

    await db.commit()
    for inv in created_or_updated:
        await db.refresh(inv)
    return created_or_updated


async def list_collection_invites(
    db: AsyncSession, collection: SiteCollection
) -> list[tuple[SiteCollectionInvite, PaymentIntent | None]]:
    result = await db.execute(
        select(SiteCollectionInvite, PaymentIntent)
        .outerjoin(
            SiteCollectionSubmission,
            SiteCollectionSubmission.id == SiteCollectionInvite.submission_id,
        )
        .outerjoin(
            PaymentIntent,
            PaymentIntent.id == SiteCollectionSubmission.payment_intent_id,
        )
        .where(SiteCollectionInvite.collection_id == collection.id)
        .order_by(desc(SiteCollectionInvite.created_at))
    )
    return [(row[0], row[1]) for row in result.all()]


async def revoke_collection_invite(
    db: AsyncSession, site: Site, collection: SiteCollection, invite_id: UUID
) -> SiteCollectionInvite:
    invite = (
        await db.execute(
            select(SiteCollectionInvite).where(
                SiteCollectionInvite.id == invite_id,
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.site_id == site.id,
            )
        )
    ).scalars().first()
    if invite is None:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    invite.status = "revoked"
    invite.updated_at = utc_now()
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite


async def _is_site_admin_user(db: AsyncSession, site: Site, user: User | None) -> bool:
    if user is None:
        return False
    if site.owner_id == user.id:
        return True
    membership = (
        await db.execute(
            select(SiteMembership.id).where(
                SiteMembership.site_id == site.id,
                SiteMembership.user_id == user.id,
            )
        )
    ).first()
    return membership is not None


async def _find_matching_invite_for_actor(
    db: AsyncSession,
    collection_id: UUID,
    *,
    user: User | None = None,
    phone_e164: str | None = None,
) -> SiteCollectionInvite | None:
    conditions = []
    if user is not None:
        conditions.append(SiteCollectionInvite.invitee_user_id == user.id)
        if user.email:
            conditions.append(SiteCollectionInvite.invitee_email == user.email.strip().lower())
        if user.address:
            conditions.append(SiteCollectionInvite.invitee_wallet == user.address)
        links = (
            await db.execute(
                select(WhatsAppLink.phone_e164).where(WhatsAppLink.merchant_id == user.id)
            )
        ).scalars().all()
        for ph in links:
            if ph:
                conditions.append(SiteCollectionInvite.invitee_phone_e164 == ph)
    if phone_e164:
        conditions.append(SiteCollectionInvite.invitee_phone_e164 == phone_e164)

    if not conditions:
        return None

    return (
        await db.execute(
            select(SiteCollectionInvite).where(
                SiteCollectionInvite.collection_id == collection_id,
                SiteCollectionInvite.status != "revoked",
                or_(*conditions),
            )
        )
    ).scalars().first()


async def authorize_collection_access(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
    current_user: User | None = None,
    phone_e164: str | None = None,
    invite_token: str | None = None,
    access_token: str | None = None,
) -> tuple[str, SiteCollectionInvite | None]:
    """Verify whether the caller can view/pay this collection.

    Returns (access_via, matched_invite). Raises 403 for unauthorized private access.
    """
    if collection.visibility != "private":
        return "public", None

    # 1. Explicit personal invite token (works for both restricted & link modes)
    clean_invite = (invite_token or "").strip()
    if clean_invite:
        invite = (
            await db.execute(
                select(SiteCollectionInvite).where(
                    SiteCollectionInvite.collection_id == collection.id,
                    SiteCollectionInvite.invite_token == clean_invite,
                    SiteCollectionInvite.status != "revoked",
                )
            )
        ).scalars().first()
        if invite is not None:
            return "invite", invite

    # 2. Signed-in user or WhatsApp phone matching an active invite
    matched_invite = await _find_matching_invite_for_actor(
        db, collection.id, user=current_user, phone_e164=phone_e164
    )
    if matched_invite is not None:
        return "invite", matched_invite

    # 3. Google Docs-style "Anyone with the link" token
    clean_access = (access_token or "").strip()
    if (
        collection.access_mode == "link"
        and clean_access
        and collection.share_token
        and hmac.compare_digest(clean_access, collection.share_token)
    ):
        return "share_link", None

    # 4. Site owner or delegated site_admin can always preview/access
    if await _is_site_admin_user(db, site, current_user):
        return "site_admin", None

    if collection.access_mode == "link":
        detail = "This private collection requires a valid share link or invitation from the site admin."
    else:
        detail = "This is a private invite-only collection. Open your personal invite link or sign in with the invited email, phone, or wallet."
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


async def list_user_invited_collections(
    db: AsyncSession,
    user: User,
    *,
    site_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Return active published private collections this signed-in user is invited to."""
    conditions = [SiteCollectionInvite.invitee_user_id == user.id]
    if user.email:
        conditions.append(SiteCollectionInvite.invitee_email == user.email.strip().lower())
    if user.address:
        conditions.append(SiteCollectionInvite.invitee_wallet == user.address)
    links = (
        await db.execute(
            select(WhatsAppLink.phone_e164).where(WhatsAppLink.merchant_id == user.id)
        )
    ).scalars().all()
    for ph in links:
        if ph:
            conditions.append(SiteCollectionInvite.invitee_phone_e164 == ph)

    query = (
        select(SiteCollectionInvite, SiteCollection, Site, SiteCategory)
        .join(SiteCollection, SiteCollection.id == SiteCollectionInvite.collection_id)
        .join(Site, Site.id == SiteCollection.site_id)
        .outerjoin(SiteCategory, SiteCategory.id == SiteCollection.category_id)
        .where(
            SiteCollectionInvite.status != "revoked",
            SiteCollection.visibility == "private",
            SiteCollection.status == "published",
            or_(*conditions),
        )
        .order_by(desc(SiteCollectionInvite.created_at))
    )
    if site_id is not None:
        query = query.where(Site.id == site_id)

    rows = (await db.execute(query)).all()
    seen_collections: set[UUID] = set()
    items: list[dict[str, Any]] = []
    for invite, col, site, cat in rows:
        if col.id in seen_collections:
            continue
        seen_collections.add(col.id)
        items.append(
            {
                "invite_id": str(invite.id),
                "invite_token": invite.invite_token,
                "invite_status": invite.status,
                "site_id": str(site.id),
                "site_name": site.name,
                "site_slug": site.slug,
                "collection_id": str(col.id),
                "name": col.name,
                "slug": col.slug,
                "description": col.description,
                "amount_ngn": col.amount_ngn,
                "fee_bearer": col.fee_bearer,
                "has_form": bool(col.form_fields),
                "form_field_count": len(col.form_fields or []),
                "category_id": str(cat.id) if cat else None,
                "category_name": cat.name if cat else None,
                "category_slug": cat.slug if cat else None,
                "access_mode": col.access_mode,
                "online_checkout_ready": col.status == "published" and site.fossapay_setup_status == "ready",
                "pay_path": f"/{site.slug}/collections/{col.slug}?invite={invite.invite_token}",
                "invited_at": invite.created_at,
                "paid_at": invite.paid_at,
            }
        )
    return items


async def list_collection_submissions(
    db: AsyncSession, collection: SiteCollection
) -> list[tuple[SiteCollectionSubmission, PaymentIntent | None]]:
    result = await db.execute(
        select(SiteCollectionSubmission, PaymentIntent)
        .outerjoin(
            PaymentIntent,
            PaymentIntent.id == SiteCollectionSubmission.payment_intent_id,
        )
        .where(SiteCollectionSubmission.collection_id == collection.id)
        .order_by(desc(SiteCollectionSubmission.created_at))
    )
    return [(row[0], row[1]) for row in result.all()]
