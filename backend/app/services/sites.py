import copy
import json
import re
import unicodedata
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.site import Site, utc_now
from app.models.site_collection import SiteMembership
from app.services.site_templates import get_template_data
from app.models.user import User

ALLOWED_COMPONENT_TYPES = frozenset(
    {
        "Hero",
        "StatsStrip",
        "FeatureGrid",
        "ScheduleBlock",
        "TeamBlock",
        "FaqBlock",
        "ContactBanner",
        "TextBlock",
        "ImageBlock",
        "ButtonBlock",
        "ColumnsBlock",
        "SpacerBlock",
    }
)
COMPONENT_PROPS = {
    "Hero": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "badgeText",
            "primaryCtaLabel",
            "primaryCtaUrl",
            "secondaryCtaLabel",
            "secondaryCtaUrl",
            "imageUrl",
            "backgroundColor",
            "textColor",
            "accentColor",
            "alignment",
            "layout",
            "surfaceStyle",
            "spacing",
            "headingSize",
        }
    ),
    "StatsStrip": frozenset(
        {
            "id",
            "stat1Value",
            "stat1Label",
            "stat2Value",
            "stat2Label",
            "stat3Value",
            "stat3Label",
            "stat4Value",
            "stat4Label",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "FeatureGrid": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "card1Tag",
            "card1Title",
            "card1Body",
            "card2Tag",
            "card2Title",
            "card2Body",
            "card3Tag",
            "card3Title",
            "card3Body",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "ScheduleBlock": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "event1Date",
            "event1Title",
            "event1Meta",
            "event1Body",
            "event2Date",
            "event2Title",
            "event2Meta",
            "event2Body",
            "event3Date",
            "event3Title",
            "event3Meta",
            "event3Body",
            "event4Date",
            "event4Title",
            "event4Meta",
            "event4Body",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "TeamBlock": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "member1Name",
            "member1Role",
            "member1Bio",
            "member1ImageUrl",
            "member2Name",
            "member2Role",
            "member2Bio",
            "member2ImageUrl",
            "member3Name",
            "member3Role",
            "member3Bio",
            "member3ImageUrl",
            "member4Name",
            "member4Role",
            "member4Bio",
            "member4ImageUrl",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "FaqBlock": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "faq1Question",
            "faq1Answer",
            "faq2Question",
            "faq2Answer",
            "faq3Question",
            "faq3Answer",
            "faq4Question",
            "faq4Answer",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "ContactBanner": frozenset(
        {
            "id",
            "eyebrow",
            "title",
            "subtitle",
            "email",
            "location",
            "hours",
            "primaryCtaLabel",
            "primaryCtaUrl",
            "secondaryCtaLabel",
            "secondaryCtaUrl",
            "backgroundColor",
            "textColor",
            "accentColor",
        }
    ),
    "TextBlock": frozenset(
        {"id", "eyebrow", "title", "body", "backgroundColor", "textColor", "alignment", "spacing", "textSize"}
    ),
    "ImageBlock": frozenset({"id", "imageUrl", "alt", "caption", "width"}),
    "ButtonBlock": frozenset(
        {"id", "label", "url", "backgroundColor", "textColor", "alignment"}
    ),
    "ColumnsBlock": frozenset(
        {"id", "eyebrow", "leftTitle", "leftBody", "rightTitle", "rightBody", "backgroundColor", "textColor", "accentColor"}
    ),
    "SpacerBlock": frozenset({"id", "size"}),
}
ROOT_PROPS = frozenset(
    {
        "title",
        "brandName",
        "brandTagline",
        "logoUrl",
        "backgroundColor",
        "surfaceColor",
        "textColor",
        "primaryColor",
        "accentColor",
        "fontFamily",
        "pageWidth",
        "buttonRadius",
        "headerStyle",
        "announcementText",
        "announcementHref",
        "navCtaLabel",
        "navCtaUrl",
    }
)
COLOR_PROPS = frozenset(
    {"backgroundColor", "surfaceColor", "textColor", "primaryColor", "accentColor"}
)
IMAGE_URL_PROPS = frozenset(
    {"imageUrl", "logoUrl", "member1ImageUrl", "member2ImageUrl", "member3ImageUrl", "member4ImageUrl"}
)
LINK_URL_PROPS = frozenset(
    {"url", "primaryCtaUrl", "secondaryCtaUrl", "announcementHref", "navCtaUrl"}
)
FRAGMENT_LINK_PATTERN = re.compile(r"#[a-zA-Z][a-zA-Z0-9_-]{0,63}\Z")
RELATIVE_ASSET_PATTERN = re.compile(r"/[a-zA-Z0-9._/-]{1,200}\Z")
ENUM_PROPS = {
    "alignment": frozenset({"left", "center", "right"}),
    "layout": frozenset({"split", "centered", "editorial", "banner"}),
    "surfaceStyle": frozenset({"solid", "gradient", "grid"}),
    "spacing": frozenset({"compact", "comfortable", "spacious"}),
    "width": frozenset({"small", "medium", "large"}),
    "headingSize": frozenset({"small", "medium", "large"}),
    "textSize": frozenset({"small", "medium", "large"}),
    "size": frozenset({"compact", "comfortable", "spacious"}),
    "fontFamily": frozenset({"sans", "serif", "mono", "editorial", "modern", "geometric", "classic"}),
    "pageWidth": frozenset({"narrow", "standard", "wide"}),
    "buttonRadius": frozenset({"sharp", "rounded", "pill"}),
    "headerStyle": frozenset({"solid", "glass", "minimal"}),
}
COLOR_PATTERN = re.compile(
    r"(?:#[\da-f]{3,8}|[a-z]+|rgba?\([\d.%\s,]+\))\Z",
    re.IGNORECASE,
)
RESERVED_SLUGS = frozenset(
    {
        "admin",
        "api",
        "app",
        "checkout",
        "my-collections",
        "pay",
        "payments",
        "payroll",
        "settings",
        "sites",
        "transactions",
        "v1",
    }
)
MAX_PAGE_BYTES = 256 * 1024
MAX_PAGE_SECTIONS = 50
MAX_SECTION_DEPTH = 20
MAX_SLUG_LENGTH = 48
MAX_SITE_NAME_LENGTH = 80


def normalize_site_slug(value: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", value.strip())
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    slug = slug[:MAX_SLUG_LENGTH].rstrip("-")
    if not slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a site name that can be used as a URL.",
        )
    if slug in RESERVED_SLUGS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="That URL is reserved by Veil.",
        )
    return slug


def validate_page_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) - {"root", "content", "zones"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page data is invalid.",
        )
    if not isinstance(data.get("root"), dict) or not isinstance(data.get("content"), list):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page data is missing its root or content.",
        )
    root_props = data["root"].get("props", {})
    if not isinstance(root_props, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page settings are invalid.",
        )
    _validate_props(root_props, ROOT_PROPS)
    try:
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page data must contain JSON values only.",
        ) from exc
    if len(encoded.encode("utf-8")) > MAX_PAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The page is too large to save.",
        )

    section_count = _validate_content(data["content"], 0)
    zones = data.get("zones", {})
    if not isinstance(zones, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page zones are invalid.",
        )
    for zone_content in zones.values():
        section_count += _validate_content(zone_content, 0)
    if section_count > MAX_PAGE_SECTIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A site can contain at most {MAX_PAGE_SECTIONS} sections.",
        )
    return data


def _validate_content(content: Any, depth: int) -> int:
    if not isinstance(content, list) or depth > MAX_SECTION_DEPTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The page content structure is invalid.",
        )

    count = 0
    for item in content:
        component_type = item.get("type") if isinstance(item, dict) else None
        if not isinstance(component_type, str) or component_type not in ALLOWED_COMPONENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The page contains an unsupported component.",
            )
        if not isinstance(item.get("props", {}), dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The page component properties are invalid.",
            )
        props = item.get("props", {})
        _validate_props(props, COMPONENT_PROPS[component_type])
        count += 1
        for nested in props.values():
            if isinstance(nested, list) and nested and isinstance(nested[0], dict):
                count += _validate_content(nested, depth + 1)
    return count


def _validate_props(props: dict[str, Any], allowed_props: frozenset[str]) -> None:
    for key, value in props.items():
        if key not in allowed_props or not isinstance(value, str):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The page contains invalid component properties.",
            )
        if key in COLOR_PROPS and value.strip() and not COLOR_PATTERN.fullmatch(value.strip()):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Colors must be CSS color names, hex values, or RGB values.",
            )
        if (key in IMAGE_URL_PROPS or key in LINK_URL_PROPS) and value:
            candidate = value.strip()
            if key in LINK_URL_PROPS and FRAGMENT_LINK_PATTERN.fullmatch(candidate):
                safe_url = True
            elif (
                key in IMAGE_URL_PROPS
                and RELATIVE_ASSET_PATTERN.fullmatch(candidate)
                and ".." not in candidate
                and "//" not in candidate
            ):
                safe_url = True
            else:
                try:
                    parsed_url = urlsplit(candidate)
                    safe_url = (
                        parsed_url.scheme in {"http", "https"}
                        and bool(parsed_url.netloc)
                        and parsed_url.username is None
                        and parsed_url.password is None
                    )
                except ValueError:
                    safe_url = False
            if not safe_url:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Images and links must use an HTTP or HTTPS URL.",
                )
        if key in ENUM_PROPS and value not in ENUM_PROPS[key]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The page contains an unsupported style option.",
            )


async def list_owned_sites(db: AsyncSession, owner: User) -> list[Site]:
    result = await db.execute(
        select(Site)
        .outerjoin(SiteMembership, SiteMembership.site_id == Site.id)
        .where((Site.owner_id == owner.id) | (SiteMembership.user_id == owner.id))
        .distinct()
        .order_by(Site.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_owned_site(db: AsyncSession, owner: User, site_id: UUID) -> Site:
    result = await db.execute(
        select(Site)
        .outerjoin(SiteMembership, SiteMembership.site_id == Site.id)
        .where(
            Site.id == site_id,
            (Site.owner_id == owner.id) | (SiteMembership.user_id == owner.id),
        )
        .distinct()
    )
    site = result.scalars().first()
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    return site


async def _commit_site(db: AsyncSession, site: Site) -> Site:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That site URL is already taken.",
        ) from exc
    await db.refresh(site)
    return site


async def create_site(
    db: AsyncSession,
    owner: User,
    *,
    name: str,
    slug: str,
    template_id: str = "community",
) -> Site:
    normalized_name = name.strip()
    if not normalized_name or len(normalized_name) > MAX_SITE_NAME_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Site names must be between 1 and {MAX_SITE_NAME_LENGTH} characters.",
        )
    site = Site(
        owner_id=owner.id,
        name=normalized_name,
        slug=normalize_site_slug(slug),
        draft_data=get_template_data(template_id),
    )
    db.add(site)
    return await _commit_site(db, site)


async def update_site(
    db: AsyncSession,
    site: Site,
    *,
    name: str | None,
    slug: str | None,
) -> Site:
    if name is not None:
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > MAX_SITE_NAME_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Site names must be between 1 and {MAX_SITE_NAME_LENGTH} characters.",
            )
        site.name = normalized_name
    if slug is not None:
        if site.slug_locked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A published site's URL cannot be changed.",
            )
        site.slug = normalize_site_slug(slug)
    site.updated_at = utc_now()
    return await _commit_site(db, site)


async def save_site_draft(
    db: AsyncSession,
    site: Site,
    data: dict[str, Any],
) -> Site:
    validated = copy.deepcopy(validate_page_data(data))
    site.draft_data = validated
    root_props = validated.get("root", {}).get("props", {})
    if "logoUrl" in root_props:
        site.logo_url = (root_props.get("logoUrl") or "").strip() or None
    site.updated_at = utc_now()
    return await _commit_site(db, site)


async def publish_site(db: AsyncSession, site: Site) -> Site:
    validated = copy.deepcopy(validate_page_data(site.draft_data))
    site.published_data = validated
    root_props = validated.get("root", {}).get("props", {})
    if "logoUrl" in root_props:
        site.logo_url = (root_props.get("logoUrl") or "").strip() or None
    site.status = "published"
    site.slug_locked = True
    site.published_at = utc_now()
    site.updated_at = site.published_at
    return await _commit_site(db, site)


async def unpublish_site(db: AsyncSession, site: Site) -> Site:
    site.published_data = None
    site.status = "draft"
    site.published_at = None
    site.updated_at = utc_now()
    return await _commit_site(db, site)


async def get_public_site(db: AsyncSession, slug: str) -> Site:
    result = await db.execute(
        select(Site).where(
            Site.slug == slug,
            Site.status == "published",
            Site.published_data.is_not(None),
        )
    )
    site = result.scalars().first()
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    return site
