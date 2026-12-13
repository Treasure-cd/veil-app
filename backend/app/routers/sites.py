from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.site import Site
from app.models.site_collection import (
    SiteAuditEvent,
    SiteCategory,
    SiteCollection,
    SiteSubscription,
)
from app.models.user import User
from app.routers.dependencies import get_current_user, get_optional_user
from app.services import site_collections as collection_service
from app.services import sites as site_service
from app.services.notifications import (
    get_subscription_categories_map,
    get_user_subscribed_categories_for_site,
    is_subscribed_to_site,
    list_user_subscriptions,
    subscribe_to_site,
    unsubscribe_from_site,
)
from app.services.site_memberships import (
    get_site_with_role,
    invite_site_admin,
    list_manageable_sites,
    list_site_memberships,
    remove_site_admin,
)
from app.services.site_assets import CloudinarySiteAssetStorage, is_cloudinary_logo_configured
from app.services.site_templates import get_template_data, list_templates
from app.services.phone_numbers import normalize_phone_number
from app.services.whatsapp_linking import mask_phone
from core.session import get_session
from sqlalchemy import desc, func
from sqlmodel import select

router = APIRouter(tags=["sites"])


class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(min_length=1, max_length=120)
    template_id: str = Field(default="community", min_length=1, max_length=40)


class SiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    slug: str | None = Field(default=None, min_length=1, max_length=120)


class SiteDraftUpdate(BaseModel):
    data: dict[str, Any]


class SiteMemberInvite(BaseModel):
    identifier: str = Field(min_length=3, max_length=255)


class SiteSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    status: str
    logo_url: str | None = None
    logo_upload_configured: bool = False
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None
    my_role: str = "owner"


class SiteDetails(SiteSummary):
    draft_data: dict[str, Any]


def _site_summary(site: Site, *, role: str = "owner") -> SiteSummary:
    return SiteSummary(
        id=site.id,
        name=site.name,
        slug=site.slug,
        status=site.status,
        logo_url=site.logo_url,
        logo_upload_configured=is_cloudinary_logo_configured(),
        created_at=site.created_at,
        updated_at=site.updated_at,
        published_at=site.published_at,
        my_role=role,
    )


def _site_details(site: Site, *, role: str = "owner") -> SiteDetails:
    return SiteDetails(
        id=site.id,
        name=site.name,
        slug=site.slug,
        status=site.status,
        logo_url=site.logo_url,
        logo_upload_configured=is_cloudinary_logo_configured(),
        created_at=site.created_at,
        updated_at=site.updated_at,
        published_at=site.published_at,
        draft_data=site.draft_data,
        my_role=role,
    )


class PublicSiteResponse(BaseModel):
    name: str
    slug: str
    data: dict[str, Any]
    published_at: datetime | None
    categories: list[dict[str, Any]] = Field(default_factory=list)
    my_category_ids: list[str] = Field(default_factory=list)
    my_categories: list[dict[str, Any]] = Field(default_factory=list)
    my_private_invites: list[dict[str, Any]] = Field(default_factory=list)
    collections: list[dict[str, Any]] = Field(default_factory=list)


def _public_response(
    site: Site,
    collections: list[SiteCollection] | None = None,
    *,
    categories: list[SiteCategory] | None = None,
    my_categories: list[SiteCategory] | None = None,
    my_private_invites: list[dict[str, Any]] | None = None,
) -> PublicSiteResponse:
    wallet_ready = site.fossapay_setup_status == "ready"
    cats_list = categories or []
    cats_by_id = {c.id: c for c in cats_list}
    my_cat_list = my_categories or []
    my_cat_ids = {c.id for c in my_cat_list}

    col_counts: dict[UUID, int] = {}
    for col in collections or []:
        if col.category_id is not None:
            col_counts[col.category_id] = col_counts.get(col.category_id, 0) + 1

    # Order signed-in user's subscribed categories first while preserving recency within each bucket.
    ordered_collections = list(collections or [])
    if my_cat_ids:
        ordered_collections.sort(
            key=lambda c: 0 if (c.category_id in my_cat_ids) else 1
        )

    return PublicSiteResponse(
        name=site.name,
        slug=site.slug,
        data=site.published_data or {},
        published_at=site.published_at,
        categories=[
            {
                "id": str(cat.id),
                "name": cat.name,
                "slug": cat.slug,
                "description": cat.description,
                "collection_count": col_counts.get(cat.id, 0),
            }
            for cat in cats_list
        ],
        my_category_ids=[str(c.id) for c in my_cat_list],
        my_categories=[
            {"id": str(c.id), "name": c.name, "slug": c.slug}
            for c in my_cat_list
        ],
        my_private_invites=my_private_invites or [],
        collections=[
            {
                "id": str(collection.id),
                "name": collection.name,
                "slug": collection.slug,
                "description": collection.description,
                "amount_ngn": collection.amount_ngn,
                "fee_bearer": collection.fee_bearer,
                "category_id": str(collection.category_id) if collection.category_id else None,
                "category_name": cats_by_id[collection.category_id].name
                if collection.category_id and collection.category_id in cats_by_id
                else None,
                "category_slug": cats_by_id[collection.category_id].slug
                if collection.category_id and collection.category_id in cats_by_id
                else None,
                "in_my_category": bool(
                    my_cat_ids and collection.category_id in my_cat_ids
                ),
                "visibility": collection.visibility,
                "has_form": bool(collection.form_fields),
                "form_field_count": len(collection.form_fields or []),
                "historical_teller_enabled": bool(collection.historical_teller_enabled),
                "online_checkout_ready": collection.status == "published" and wallet_ready,
                "published_at": collection.published_at,
            }
            for collection in ordered_collections
        ],
    )


@router.get("/site-templates")
async def get_site_templates():
    return list_templates()


@router.get("/site-templates/{template_id}")
async def read_site_template(template_id: str):
    return {"id": template_id, "data": get_template_data(template_id)}


@router.get("/sites", response_model=list[SiteSummary])
async def list_sites(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    rows = await list_manageable_sites(db, current_user)
    return [_site_summary(site, role=role) for site, role in rows]


@router.post(
    "/sites",
    response_model=SiteDetails,
    status_code=status.HTTP_201_CREATED,
)
async def create_site(
    payload: SiteCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.create_site(
        db,
        current_user,
        name=payload.name,
        slug=payload.slug,
        template_id=payload.template_id,
    )
    return _site_details(site, role="owner")


@router.post("/sites/{site_id}/logo")
async def upload_site_logo(
    site_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id)
    data = await file.read()
    stored = await CloudinarySiteAssetStorage().upload_logo(data=data, filename=file.filename, site_id=str(site.id))
    site.logo_url = stored.secure_url
    draft_data = dict(site.draft_data or {})
    root = dict(draft_data.get("root") or {})
    root["props"] = {**dict(root.get("props") or {}), "logoUrl": stored.secure_url}
    draft_data["root"] = root
    site.draft_data = draft_data
    if site.status == "published":
        published_data = dict(site.published_data or draft_data)
        published_root = dict(published_data.get("root") or {})
        published_root["props"] = {**dict(published_root.get("props") or {}), "logoUrl": stored.secure_url}
        published_data["root"] = published_root
        site.published_data = published_data
    await db.commit()
    return {"logo_url": site.logo_url}


@router.get("/sites/{site_id}", response_model=SiteDetails)
async def read_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    return _site_details(site, role=role)


@router.patch("/sites/{site_id}", response_model=SiteDetails)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="owner")
    updated = await site_service.update_site(
        db,
        site,
        name=payload.name,
        slug=payload.slug,
    )
    return _site_details(updated, role=role)


@router.put("/sites/{site_id}/draft", response_model=SiteDetails)
async def save_draft(
    site_id: UUID,
    payload: SiteDraftUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    updated = await site_service.save_site_draft(db, site, payload.data)
    return _site_details(updated, role=role)


@router.post("/sites/{site_id}/publish", response_model=SiteDetails)
async def publish_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    updated = await site_service.publish_site(db, site)
    return _site_details(updated, role=role)


@router.post("/sites/{site_id}/unpublish", response_model=SiteDetails)
async def unpublish_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    updated = await site_service.unpublish_site(db, site)
    return _site_details(updated, role=role)


@router.get("/sites/{site_id}/members")
async def list_members(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id)
    return await list_site_memberships(db, site)


@router.post("/sites/{site_id}/members", status_code=status.HTTP_201_CREATED)
async def invite_member(
    site_id: UUID,
    payload: SiteMemberInvite,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="owner")
    membership = await invite_site_admin(db, site=site, actor=current_user, identifier=payload.identifier)
    return {"id": str(membership.id), "site_id": str(site.id), "user_id": str(membership.user_id), "role": membership.role}


@router.delete("/sites/{site_id}/members/{membership_id}")
async def remove_member(
    site_id: UUID,
    membership_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="owner")
    await remove_site_admin(db, site=site, actor=current_user, membership_id=membership_id)
    return {"ok": True}


@router.get("/sites/{site_id}/audit-events")
async def list_site_audit_events(
    site_id: UUID,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    rows = (
        await db.execute(
            select(SiteAuditEvent)
            .where(SiteAuditEvent.site_id == site.id)
            .order_by(desc(SiteAuditEvent.created_at))
            .limit(min(max(limit, 1), 200))
        )
    ).scalars().all()
    return [
        {
            "id": str(ev.id),
            "collection_id": str(ev.collection_id) if ev.collection_id else None,
            "actor_type": ev.actor_type,
            "actor_id": ev.actor_id,
            "action": ev.action,
            "target_type": ev.target_type,
            "target_id": ev.target_id,
            "reason": ev.reason,
            "details": ev.details,
            "created_at": ev.created_at,
        }
        for ev in rows
    ]


@router.get("/public/sites/{slug}", response_model=PublicSiteResponse)
async def read_public_site(
    slug: str,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    result = await db.execute(
        select(SiteCollection)
        .where(
            SiteCollection.site_id == site.id,
            SiteCollection.status == "published",
            SiteCollection.visibility == "public",
        )
        .order_by(desc(SiteCollection.published_at), desc(SiteCollection.created_at))
    )
    collections = list(result.scalars().all())
    categories = await collection_service.list_site_categories(db, site.id)
    my_categories: list[SiteCategory] = []
    my_private_invites: list[dict[str, Any]] = []
    if current_user is not None:
        _, my_categories = await get_user_subscribed_categories_for_site(
            db, site_id=site.id, user=current_user
        )
        my_private_invites = await collection_service.list_user_invited_collections(
            db, current_user, site_id=site.id
        )
    return _public_response(
        site,
        collections,
        categories=categories,
        my_categories=my_categories,
        my_private_invites=my_private_invites,
    )


class SiteSubscribeRequest(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    phone_e164: str | None = Field(default=None, max_length=32)
    channel: str | None = Field(default=None, max_length=16)
    category_ids: list[UUID] | None = Field(default=None, max_length=50)


class SiteUnsubscribeRequest(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    phone_e164: str | None = Field(default=None, max_length=32)


async def _active_subscriber_count(db: AsyncSession, site_id: UUID) -> int:
    val = (
        await db.execute(
            select(func.count(SiteSubscription.id)).where(
                SiteSubscription.site_id == site_id,
                SiteSubscription.is_active == True,  # noqa: E712
            )
        )
    ).scalar_one()
    return int(val or 0)


@router.get("/me/subscriptions")
async def list_my_site_subscriptions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    rows = await list_user_subscriptions(db, user=current_user)
    cat_map = await get_subscription_categories_map(db, [sub.id for sub, _ in rows])
    return [
        {
            "id": str(sub.id),
            "site_id": str(site.id),
            "site_name": site.name,
            "site_slug": site.slug,
            "site_status": site.status,
            "channel": sub.channel,
            "categories": [
                {"id": str(c.id), "name": c.name, "slug": c.slug}
                for c in cat_map.get(sub.id, [])
            ],
            "subscribed_at": sub.created_at,
        }
        for sub, site in rows
    ]


@router.get("/public/sites/{slug}/subscription-status")
async def get_public_site_subscription_status(
    slug: str,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    count = await _active_subscriber_count(db, site.id)
    categories = await collection_service.list_site_categories(db, site.id)
    subscribed = False
    subscribed_categories: list[SiteCategory] = []
    if current_user is not None:
        subscribed, subscribed_categories = await get_user_subscribed_categories_for_site(
            db, site_id=site.id, user=current_user
        )
    return {
        "site_id": str(site.id),
        "site_slug": site.slug,
        "subscribed": subscribed,
        "subscriber_count": count,
        "category_ids": [str(c.id) for c in subscribed_categories],
        "categories": [
            {"id": str(c.id), "name": c.name, "slug": c.slug, "description": c.description}
            for c in categories
        ],
    }


@router.post("/public/sites/{slug}/subscribe")
async def subscribe_public_site(
    slug: str,
    payload: SiteSubscribeRequest | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    req = payload or SiteSubscribeRequest()
    clean_email = (req.email or "").strip().lower() or None
    if clean_email and ("@" not in clean_email or "." not in clean_email.split("@")[-1]):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")

    clean_phone: str | None = None
    if req.phone_e164 and req.phone_e164.strip():
        try:
            raw_phone = req.phone_e164.strip()
            clean_phone = normalize_phone_number(
                raw_phone if raw_phone.startswith("+") else f"+{raw_phone}"
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="Enter a valid WhatsApp phone number with country code (e.g. +2348012345678).",
            ) from exc

    if current_user is None and not clean_email and not clean_phone:
        raise HTTPException(
            status_code=422,
            detail="Sign in or provide a WhatsApp number or email address to subscribe.",
        )

    channel = (req.channel or "").strip().lower() or None
    if channel and channel not in {"whatsapp", "email", "both"}:
        raise HTTPException(status_code=422, detail="Unsupported notification channel.")

    sub, created = await subscribe_to_site(
        db,
        site=site,
        user=current_user,
        phone_e164=clean_phone,
        email=clean_email,
        channel=channel,
        category_ids=req.category_ids,
    )
    count = await _active_subscriber_count(db, site.id)
    cat_map = await get_subscription_categories_map(db, [sub.id])
    chosen_cats = cat_map.get(sub.id, [])
    return {
        "id": str(sub.id),
        "site_id": str(site.id),
        "site_slug": site.slug,
        "subscribed": True,
        "already_subscribed": not created,
        "channel": sub.channel,
        "category_ids": [str(c.id) for c in chosen_cats],
        "categories": [{"id": str(c.id), "name": c.name, "slug": c.slug} for c in chosen_cats],
        "subscriber_count": count,
    }


@router.post("/public/sites/{slug}/unsubscribe")
async def unsubscribe_public_site(
    slug: str,
    payload: SiteUnsubscribeRequest | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    req = payload or SiteUnsubscribeRequest()
    clean_email = (req.email or "").strip().lower() or None
    clean_phone: str | None = None
    if req.phone_e164 and req.phone_e164.strip():
        try:
            raw_phone = req.phone_e164.strip()
            clean_phone = normalize_phone_number(
                raw_phone if raw_phone.startswith("+") else f"+{raw_phone}"
            )
        except ValueError:
            clean_phone = None

    if current_user is None and not clean_email and not clean_phone:
        raise HTTPException(
            status_code=422,
            detail="Sign in or provide the subscribed WhatsApp number or email address.",
        )

    removed = await unsubscribe_from_site(
        db,
        site=site,
        user=current_user,
        phone_e164=clean_phone,
        email=clean_email,
    )
    count = await _active_subscriber_count(db, site.id)
    return {
        "site_id": str(site.id),
        "site_slug": site.slug,
        "subscribed": False,
        "unsubscribed": removed,
        "subscriber_count": count,
    }


@router.get("/sites/{site_id}/subscribers")
async def list_site_subscribers(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    rows = (
        await db.execute(
            select(SiteSubscription)
            .where(
                SiteSubscription.site_id == site.id,
                SiteSubscription.is_active == True,  # noqa: E712
            )
            .order_by(desc(SiteSubscription.created_at))
        )
    ).scalars().all()
    cat_map = await get_subscription_categories_map(db, [r.id for r in rows])
    return {
        "site_id": str(site.id),
        "count": len(rows),
        "whatsapp_count": sum(1 for r in rows if r.phone_e164),
        "email_count": sum(1 for r in rows if r.email),
        "subscribers": [
            {
                "id": str(r.id),
                "channel": r.channel,
                "has_user": r.user_id is not None,
                "phone_masked": mask_phone(r.phone_e164) if r.phone_e164 else None,
                "email": r.email,
                "categories": [
                    {"id": str(c.id), "name": c.name, "slug": c.slug}
                    for c in cat_map.get(r.id, [])
                ],
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }
