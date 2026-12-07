from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.site import Site
from app.models.site_collection import SiteAuditEvent
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services import sites as site_service
from app.services.site_memberships import (
    get_site_with_role,
    invite_site_admin,
    list_manageable_sites,
    list_site_memberships,
    remove_site_admin,
)
from core.session import get_session
from sqlalchemy import desc
from sqlmodel import select

router = APIRouter(tags=["sites"])


class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(min_length=1, max_length=120)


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
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None
    my_role: str = "owner"


class SiteDetails(SiteSummary):
    draft_data: dict[str, Any]


class PublicSiteResponse(BaseModel):
    name: str
    slug: str
    data: dict[str, Any]
    published_at: datetime | None


def _public_response(site: Site) -> PublicSiteResponse:
    return PublicSiteResponse(
        name=site.name,
        slug=site.slug,
        data=site.published_data or {},
        published_at=site.published_at,
    )


@router.get("/sites", response_model=list[SiteSummary])
async def list_sites(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    rows = await list_manageable_sites(db, current_user)
    return [
        SiteSummary(
            id=site.id,
            name=site.name,
            slug=site.slug,
            status=site.status,
            created_at=site.created_at,
            updated_at=site.updated_at,
            published_at=site.published_at,
            my_role=role,
        )
        for site, role in rows
    ]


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
    return await site_service.create_site(
        db,
        current_user,
        name=payload.name,
        slug=payload.slug,
    )


@router.get("/sites/{site_id}", response_model=SiteDetails)
async def read_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, role = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    return SiteDetails(
        id=site.id,
        name=site.name,
        slug=site.slug,
        status=site.status,
        created_at=site.created_at,
        updated_at=site.updated_at,
        published_at=site.published_at,
        draft_data=site.draft_data,
        my_role=role,
    )


@router.patch("/sites/{site_id}", response_model=SiteDetails)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="owner")
    return await site_service.update_site(
        db,
        site,
        name=payload.name,
        slug=payload.slug,
    )


@router.put("/sites/{site_id}/draft", response_model=SiteDetails)
async def save_draft(
    site_id: UUID,
    payload: SiteDraftUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_owned_site(db, current_user, site_id)
    return await site_service.save_site_draft(db, site, payload.data)


@router.post("/sites/{site_id}/publish", response_model=SiteDetails)
async def publish_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_owned_site(db, current_user, site_id)
    return await site_service.publish_site(db, site)


@router.post("/sites/{site_id}/unpublish", response_model=SiteDetails)
async def unpublish_site(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_owned_site(db, current_user, site_id)
    return await site_service.unpublish_site(db, site)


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
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    return _public_response(site)
