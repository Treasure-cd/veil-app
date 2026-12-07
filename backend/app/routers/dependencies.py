from datetime import datetime, timezone
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import AdminRole, AdminSession, AdminUser, utc_now
from app.models.user import User
from app.services.admin_auth import decode_admin_access_token
from core.config import settings
from core.session import get_session


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_session),
) -> User:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )

    scheme, separator, token = authorization.partition(" ")

    if (
        not separator
        or scheme.lower() != "bearer"
        or not token.strip()
        or " " in token.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication header",
        )

    try:
        payload = jwt.decode(
            token.strip(),
            settings.JWT_SECRET,
            algorithms=["HS256"],
        )

        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload",
            )

        try:
            user_uuid = UUID(user_id)
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid user identifier",
            )

        stmt = select(User).where(User.id == user_uuid)
        result = await db.execute(stmt)
        user = result.scalars().first()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found",
            )

        return user

    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token verification failed",
        )


async def get_optional_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_session),
) -> User | None:
    if not authorization:
        return None
    try:
        return await get_current_user(authorization=authorization, db=db)
    except HTTPException:
        return None


async def _resolve_admin_session(
    authorization: str | None,
    db: AsyncSession,
    *,
    allow_setup_only: bool,
) -> tuple[AdminUser, AdminSession]:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing admin authentication token",
        )

    scheme, separator, token = authorization.partition(" ")
    if (
        not separator
        or scheme.lower() != "bearer"
        or not token.strip()
        or " " in token.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin authentication header",
        )

    try:
        payload = decode_admin_access_token(token.strip())
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin token verification failed",
        )

    admin_id_raw = payload.get("sub")
    jti = payload.get("jti")
    if not admin_id_raw or not jti:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin token payload",
        )

    try:
        admin_uuid = UUID(str(admin_id_raw))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin identifier",
        )

    session = (
        await db.execute(
            select(AdminSession).where(
                AdminSession.admin_user_id == admin_uuid,
                AdminSession.token_jti == str(jti),
            )
        )
    ).scalars().first()
    if session is None or session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin session has been revoked",
        )

    now = utc_now()
    expires_at = session.expires_at
    if expires_at.tzinfo is not None:
        expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
    if now >= expires_at:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin session expired",
        )

    admin = await db.get(AdminUser, admin_uuid)
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is disabled",
        )

    needs_setup = bool(
        session.setup_only
        or admin.must_complete_setup
        or not admin.email
        or not admin.password_hash
    )
    if needs_setup and not allow_setup_only:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="admin_setup_required",
        )

    return admin, session


async def get_current_admin_session_allow_setup(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_session),
) -> tuple[AdminUser, AdminSession]:
    return await _resolve_admin_session(authorization, db, allow_setup_only=True)


async def get_current_admin_session(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_session),
) -> tuple[AdminUser, AdminSession]:
    return await _resolve_admin_session(authorization, db, allow_setup_only=False)


async def get_current_admin(
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session),
) -> AdminUser:
    return ctx[0]


def require_admin_roles(*allowed_roles: AdminRole):
    allowed = {role.value for role in allowed_roles}

    async def _guard(admin: AdminUser = Depends(get_current_admin)) -> AdminUser:
        if admin.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient admin role privileges",
            )
        return admin

    return _guard
