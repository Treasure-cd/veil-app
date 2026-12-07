from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.site import Site, utc_now
from app.models.site_collection import SiteAuditEvent, SiteMembership
from app.models.user import User

SiteRole = Literal["owner", "site_admin"]


async def record_site_audit(
    db: AsyncSession,
    *,
    site_id: UUID,
    actor_type: str,
    actor_id: str | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    collection_id: UUID | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> SiteAuditEvent:
    """Append an immutable site audit event within the caller's transaction."""
    event = SiteAuditEvent(
        site_id=site_id,
        collection_id=collection_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        reason=reason.strip()[:500] if reason and reason.strip() else None,
        details=details,
    )
    db.add(event)
    return event


async def get_site_with_role(
    db: AsyncSession,
    user: User,
    site_id: UUID,
    *,
    required_role: SiteRole = "site_admin",
) -> tuple[Site, SiteRole]:
    """Resolve a site and enforce owner or site_admin authorization scoped strictly to site_id."""
    site = await db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")

    if site.owner_id == user.id:
        return site, "owner"

    membership = (
        await db.execute(
            select(SiteMembership).where(
                SiteMembership.site_id == site.id,
                SiteMembership.user_id == user.id,
            )
        )
    ).scalars().first()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")

    if required_role == "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the site owner can perform this action.",
        )
    return site, "site_admin"


async def list_manageable_sites(
    db: AsyncSession, user: User
) -> list[tuple[Site, SiteRole]]:
    """Return all sites owned by or delegated to the current user."""
    owned = (
        await db.execute(
            select(Site).where(Site.owner_id == user.id).order_by(Site.updated_at.desc())
        )
    ).scalars().all()
    owned_ids = {s.id for s in owned}
    results: list[tuple[Site, SiteRole]] = [(s, "owner") for s in owned]

    admin_rows = (
        await db.execute(
            select(Site, SiteMembership)
            .join(SiteMembership, SiteMembership.site_id == Site.id)
            .where(SiteMembership.user_id == user.id)
            .order_by(Site.updated_at.desc())
        )
    ).all()
    for site, _ in admin_rows:
        if site.id not in owned_ids:
            results.append((site, "site_admin"))
    return results


async def list_site_memberships(
    db: AsyncSession, site: Site
) -> list[dict[str, Any]]:
    """Return owner plus delegated site admins for a single site."""
    owner = await db.get(User, site.owner_id)
    members: list[dict[str, Any]] = []
    if owner is not None:
        members.append(
            {
                "id": None,
                "site_id": str(site.id),
                "user_id": str(owner.id),
                "email": owner.email,
                "address": owner.address,
                "role": "owner",
                "created_at": site.created_at,
            }
        )

    rows = (
        await db.execute(
            select(SiteMembership, User)
            .join(User, User.id == SiteMembership.user_id)
            .where(SiteMembership.site_id == site.id)
            .order_by(SiteMembership.created_at.asc())
        )
    ).all()
    for membership, member_user in rows:
        members.append(
            {
                "id": str(membership.id),
                "site_id": str(site.id),
                "user_id": str(member_user.id),
                "email": member_user.email,
                "address": member_user.address,
                "role": membership.role,
                "created_at": membership.created_at,
            }
        )
    return members


async def _find_user_for_invite(db: AsyncSession, identifier: str) -> User:
    raw = identifier.strip()
    if not raw:
        raise HTTPException(
            status_code=422, detail="Enter the user's email address or wallet address."
        )
    if "@" in raw:
        user = (
            await db.execute(select(User).where(User.email == raw.lower()))
        ).scalars().first()
    else:
        user = (
            await db.execute(select(User).where(or_(User.address == raw, User.email == raw.lower())))
        ).scalars().first()
    if user is None:
        raise HTTPException(
            status_code=404,
            detail="No Veil account found with that email or wallet address.",
        )
    if user.is_suspended:
        raise HTTPException(status_code=409, detail="Cannot invite a suspended account.")
    return user


async def invite_site_admin(
    db: AsyncSession,
    *,
    site: Site,
    actor: User,
    identifier: str,
    role: Literal["site_admin"] = "site_admin",
) -> SiteMembership:
    """Grant site_admin access to an existing user for this single site."""
    target = await _find_user_for_invite(db, identifier)
    if target.id == site.owner_id:
        raise HTTPException(
            status_code=409,
            detail="The site owner already has full access to this site.",
        )

    existing = (
        await db.execute(
            select(SiteMembership).where(
                SiteMembership.site_id == site.id,
                SiteMembership.user_id == target.id,
            )
        )
    ).scalars().first()
    if existing is not None:
        existing.role = role
        existing.updated_at = utc_now()
        db.add(existing)
        await record_site_audit(
            db,
            site_id=site.id,
            actor_type="user",
            actor_id=str(actor.id),
            action="membership_role_changed",
            target_type="site_membership",
            target_id=str(existing.id),
            details={"targetUserId": str(target.id), "role": role},
        )
        await db.commit()
        await db.refresh(existing)
        return existing

    membership = SiteMembership(
        site_id=site.id,
        user_id=target.id,
        role=role,
        invited_by_user_id=actor.id,
    )
    db.add(membership)
    await db.flush()
    await record_site_audit(
        db,
        site_id=site.id,
        actor_type="user",
        actor_id=str(actor.id),
        action="membership_invited",
        target_type="site_membership",
        target_id=str(membership.id),
        details={"targetUserId": str(target.id), "email": target.email, "role": role},
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="User is already a site member.") from exc
    await db.refresh(membership)
    return membership


async def remove_site_admin(
    db: AsyncSession,
    *,
    site: Site,
    actor: User,
    membership_id: UUID,
) -> None:
    membership = await db.get(SiteMembership, membership_id)
    if membership is None or membership.site_id != site.id:
        raise HTTPException(status_code=404, detail="Site membership not found.")
    await record_site_audit(
        db,
        site_id=site.id,
        actor_type="user",
        actor_id=str(actor.id),
        action="membership_removed",
        target_type="site_membership",
        target_id=str(membership.id),
        details={"targetUserId": str(membership.user_id), "role": membership.role},
    )
    await db.delete(membership)
    await db.commit()
