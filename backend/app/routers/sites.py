from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.site import Site
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services import sites as site_service
from core.session import get_session

router = APIRouter(tags=["sites"])


class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(min_length=1, max_length=120)


class SiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    slug: str | None = Field(default=None, min_length=1, max_length=120)


class SiteDraftUpdate(BaseModel):
    data: dict[str, Any]


class SiteSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None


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
    return await site_service.list_owned_sites(db, current_user)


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
    return await site_service.get_owned_site(db, current_user, site_id)


@router.patch("/sites/{site_id}", response_model=SiteDetails)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_owned_site(db, current_user, site_id)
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


@router.get("/public/sites/{slug}", response_model=PublicSiteResponse)
async def read_public_site(
    slug: str,
    db: AsyncSession = Depends(get_session),
):
    site = await site_service.get_public_site(db, slug)
    return _public_response(site)
