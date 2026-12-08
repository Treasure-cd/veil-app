import re
import secrets
from datetime import timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import AdminSession, AdminUser, utc_now
from app.routers.dependencies import (
    get_current_admin,
    get_current_admin_session_allow_setup,
)
from app.services.admin_auth import (
    ADMIN_WALLET_LOGIN_PREFIX,
    create_admin_access_token,
    create_admin_mfa_token,
    create_admin_session,
    decode_admin_mfa_token,
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_totp_secret,
    hash_password,
    hash_refresh_token,
    record_admin_audit,
    serialize_admin_user,
    totp_provisioning_uri,
    verify_admin_solana_signature,
    verify_password,
    verify_totp_code,
)
from core.config import settings
from core.session import get_session

router = APIRouter(
    prefix="/admin/auth",
    tags=["admin-auth"],
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _client_ip(req: Request) -> str | None:
    forwarded = req.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return req.client.host[:64] if req.client else None


def _normalize_email(value: str) -> str:
    trimmed = value.strip().lower()
    if not _EMAIL_RE.fullmatch(trimmed) or len(trimmed) > 255:
        raise ValueError("Enter a valid email address.")
    return trimmed


class AdminPasswordLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)


class AdminWalletChallengeRequest(BaseModel):
    address: str = Field(min_length=32, max_length=64)

    @field_validator("address")
    @classmethod
    def check_address(cls, v: str) -> str:
        trimmed = v.strip()
        try:
            Pubkey.from_string(trimmed)
        except ValueError as exc:
            raise ValueError("Invalid Solana wallet address") from exc
        return trimmed


class AdminWalletLoginRequest(BaseModel):
    address: str = Field(min_length=32, max_length=64)
    signature: str = Field(min_length=32, max_length=128)
    message: str = Field(min_length=10, max_length=256)

    @field_validator("address")
    @classmethod
    def check_address(cls, v: str) -> str:
        trimmed = v.strip()
        try:
            Pubkey.from_string(trimmed)
        except ValueError as exc:
            raise ValueError("Invalid Solana wallet address") from exc
        return trimmed


class AdminSetupCredentialsRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=10, max_length=256)
    fullName: Optional[str] = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)


class AdminTotpVerifyRequest(BaseModel):
    mfaToken: str = Field(min_length=10)
    code: str = Field(min_length=6, max_length=12)


class AdminTotpCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class AdminTotpDisableRequest(BaseModel):
    password: Optional[str] = Field(default=None, max_length=256)
    code: Optional[str] = Field(default=None, max_length=12)


class AdminRefreshRequest(BaseModel):
    refreshToken: str = Field(min_length=16, max_length=512)


class AdminChangePasswordRequest(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=256)
    newPassword: str = Field(min_length=10, max_length=256)


@router.post("/login")
async def admin_password_login(
    req: AdminPasswordLoginRequest,
    http_req: Request,
    db: AsyncSession = Depends(get_session),
):
    ip = _client_ip(http_req)
    user_agent = http_req.headers.get("user-agent")
    admin = (
        await db.execute(select(AdminUser).where(AdminUser.email == req.email))
    ).scalars().first()

    now = utc_now()
    if admin is not None and admin.locked_until is not None and now < admin.locked_until:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Account temporarily locked after failed login attempts. Try again later.",
        )

    if admin is None or not verify_password(req.password, admin.password_hash):
        if admin is not None:
            admin.failed_login_attempts += 1
            if admin.failed_login_attempts >= 5:
                admin.locked_until = now + timedelta(minutes=15)
            admin.updated_at = now
            db.add(admin)
            await record_admin_audit(
                db,
                action="admin_login_failed",
                resource_type="admin_user",
                resource_id=str(admin.id),
                admin=admin,
                ip_address=ip,
                status="error",
                commit=True,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is disabled",
        )

    if admin.totp_enabled and admin.totp_secret_encrypted:
        mfa_token = create_admin_mfa_token(admin.id, "password")
        return {
            "mfaRequired": True,
            "mfaToken": mfa_token,
            "setupOnly": False,
        }

    access_token, refresh_token, session = await create_admin_session(
        db,
        admin=admin,
        auth_method="password",
        setup_only=bool(admin.must_complete_setup),
        ip_address=ip,
        user_agent=user_agent,
    )
    await record_admin_audit(
        db,
        action="admin_login",
        resource_type="admin_session",
        resource_id=str(session.id),
        admin=admin,
        ip_address=ip,
        after={"authMethod": "password"},
        commit=True,
    )
    return {
        "mfaRequired": False,
        "setupOnly": session.setup_only,
        "accessToken": access_token,
        "refreshToken": refresh_token,
        "admin": serialize_admin_user(admin),
    }


@router.post("/wallet/challenge")
async def admin_wallet_challenge(
    req: AdminWalletChallengeRequest,
    db: AsyncSession = Depends(get_session),
):
    admin = (
        await db.execute(select(AdminUser).where(AdminUser.wallet_address == req.address))
    ).scalars().first()
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Wallet is not authorized for Veil Admin access.",
        )

    nonce = str(uuid4())
    admin.wallet_nonce = nonce
    admin.wallet_nonce_expires_at = utc_now() + timedelta(minutes=5)
    admin.updated_at = utc_now()
    db.add(admin)
    await db.commit()
    return {
        "nonce": nonce,
        "message": f"{ADMIN_WALLET_LOGIN_PREFIX}{nonce}",
    }


@router.post("/wallet/login")
async def admin_wallet_login(
    req: AdminWalletLoginRequest,
    http_req: Request,
    db: AsyncSession = Depends(get_session),
):
    ip = _client_ip(http_req)
    user_agent = http_req.headers.get("user-agent")
    admin = (
        await db.execute(select(AdminUser).where(AdminUser.wallet_address == req.address))
    ).scalars().first()
    if admin is None or not admin.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Wallet is not authorized for Veil Admin access.",
        )
    if not admin.wallet_nonce or not admin.wallet_nonce_expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Wallet challenge not initiated",
        )
    if utc_now() > admin.wallet_nonce_expires_at:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication challenge expired. Request a new one.",
        )

    expected_message = f"{ADMIN_WALLET_LOGIN_PREFIX}{admin.wallet_nonce}"
    if req.message != expected_message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message mismatch",
        )

    if not verify_admin_solana_signature(req.address, req.signature, req.message):
        await record_admin_audit(
            db,
            action="admin_wallet_login_failed",
            resource_type="admin_user",
            resource_id=str(admin.id),
            admin=admin,
            ip_address=ip,
            status="error",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid wallet signature",
        )

    admin.wallet_nonce = None
    admin.wallet_nonce_expires_at = None
    admin.updated_at = utc_now()
    db.add(admin)

    needs_setup = bool(admin.must_complete_setup or not admin.email or not admin.password_hash)
    if not needs_setup and admin.totp_enabled and admin.totp_secret_encrypted:
        await db.commit()
        mfa_token = create_admin_mfa_token(admin.id, "wallet")
        return {
            "mfaRequired": True,
            "mfaToken": mfa_token,
            "setupOnly": False,
        }

    access_token, refresh_token, session = await create_admin_session(
        db,
        admin=admin,
        auth_method="wallet",
        setup_only=needs_setup,
        ip_address=ip,
        user_agent=user_agent,
    )
    await record_admin_audit(
        db,
        action="admin_wallet_login",
        resource_type="admin_session",
        resource_id=str(session.id),
        admin=admin,
        ip_address=ip,
        after={"authMethod": "wallet", "setupOnly": needs_setup},
        commit=True,
    )
    return {
        "mfaRequired": False,
        "setupOnly": session.setup_only,
        "accessToken": access_token,
        "refreshToken": refresh_token,
        "admin": serialize_admin_user(admin),
    }


@router.post("/setup-credentials")
async def admin_setup_credentials(
    req: AdminSetupCredentialsRequest,
    http_req: Request,
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
    db: AsyncSession = Depends(get_session),
):
    admin, session = ctx
    existing_email = (
        await db.execute(
            select(AdminUser).where(
                AdminUser.email == req.email,
                AdminUser.id != admin.id,
            )
        )
    ).scalars().first()
    if existing_email is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An admin account with this email already exists.",
        )

    admin.email = req.email
    admin.password_hash = hash_password(req.password)
    if req.fullName and req.fullName.strip():
        admin.full_name = req.fullName.strip()
    admin.must_complete_setup = False
    admin.updated_at = utc_now()
    db.add(admin)

    session.setup_only = False
    session.token_jti = uuid4().hex
    db.add(session)
    await record_admin_audit(
        db,
        action="admin_setup_credentials",
        resource_type="admin_user",
        resource_id=str(admin.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        after={"email": admin.email, "fullName": admin.full_name},
    )
    await db.commit()
    await db.refresh(admin)
    await db.refresh(session)

    access_token = create_admin_access_token(
        admin=admin,
        jti=session.token_jti,
        setup_only=False,
        auth_method=session.auth_method,
    )
    return {
        "setupOnly": False,
        "accessToken": access_token,
        "admin": serialize_admin_user(admin),
    }


@router.post("/totp/verify")
async def admin_verify_totp(
    req: AdminTotpVerifyRequest,
    http_req: Request,
    db: AsyncSession = Depends(get_session),
):
    try:
        payload = decode_admin_mfa_token(req.mfaToken)
        admin_uuid = UUID(str(payload["sub"]))
        auth_method = str(payload.get("auth_method") or "password")
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MFA challenge expired or invalid.",
        )

    admin = await db.get(AdminUser, admin_uuid)
    if admin is None or not admin.is_active or not admin.totp_enabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin MFA is not active.",
        )
    secret = decrypt_totp_secret(admin.totp_secret_encrypted)
    if not secret or not verify_totp_code(secret, req.code):
        await record_admin_audit(
            db,
            action="admin_totp_failed",
            resource_type="admin_user",
            resource_id=str(admin.id),
            admin=admin,
            ip_address=_client_ip(http_req),
            status="error",
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid 2FA verification code.",
        )

    access_token, refresh_token, session = await create_admin_session(
        db,
        admin=admin,
        auth_method=auth_method,
        setup_only=bool(admin.must_complete_setup),
        ip_address=_client_ip(http_req),
        user_agent=http_req.headers.get("user-agent"),
    )
    await record_admin_audit(
        db,
        action="admin_login_mfa",
        resource_type="admin_session",
        resource_id=str(session.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        after={"authMethod": auth_method},
        commit=True,
    )
    return {
        "mfaRequired": False,
        "setupOnly": session.setup_only,
        "accessToken": access_token,
        "refreshToken": refresh_token,
        "admin": serialize_admin_user(admin),
    }


@router.post("/totp/setup")
async def admin_setup_totp(
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
    db: AsyncSession = Depends(get_session),
):
    admin, _ = ctx
    if admin.totp_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="2FA is already enabled on this account.",
        )
    secret = generate_totp_secret()
    admin.totp_secret_encrypted = encrypt_totp_secret(secret)
    admin.updated_at = utc_now()
    db.add(admin)
    await db.commit()
    label = admin.email or admin.wallet_address or str(admin.id)
    return {
        "secret": secret,
        "otpauthUrl": totp_provisioning_uri(secret, label),
    }


@router.post("/totp/confirm")
async def admin_confirm_totp(
    req: AdminTotpCodeRequest,
    http_req: Request,
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
    db: AsyncSession = Depends(get_session),
):
    admin, _ = ctx
    secret = decrypt_totp_secret(admin.totp_secret_encrypted)
    if not secret:
        raise HTTPException(status_code=400, detail="Start 2FA setup first.")
    if not verify_totp_code(secret, req.code):
        raise HTTPException(status_code=400, detail="Invalid 2FA verification code.")

    admin.totp_enabled = True
    admin.updated_at = utc_now()
    db.add(admin)
    await record_admin_audit(
        db,
        action="admin_totp_enabled",
        resource_type="admin_user",
        resource_id=str(admin.id),
        admin=admin,
        ip_address=_client_ip(http_req),
    )
    await db.commit()
    await db.refresh(admin)
    return {"admin": serialize_admin_user(admin)}


@router.post("/totp/disable")
async def admin_disable_totp(
    req: AdminTotpDisableRequest,
    http_req: Request,
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_session),
):
    if not admin.totp_enabled:
        return {"admin": serialize_admin_user(admin)}
    secret = decrypt_totp_secret(admin.totp_secret_encrypted)
    code_ok = bool(secret and req.code and verify_totp_code(secret, req.code))
    password_ok = bool(req.password and verify_password(req.password, admin.password_hash))
    if not (code_ok or password_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Provide a valid password or current 2FA code to disable 2FA.",
        )

    admin.totp_enabled = False
    admin.totp_secret_encrypted = None
    admin.updated_at = utc_now()
    db.add(admin)
    await record_admin_audit(
        db,
        action="admin_totp_disabled",
        resource_type="admin_user",
        resource_id=str(admin.id),
        admin=admin,
        ip_address=_client_ip(http_req),
        status="warn",
    )
    await db.commit()
    await db.refresh(admin)
    return {"admin": serialize_admin_user(admin)}


@router.post("/refresh")
async def admin_refresh_token(
    req: AdminRefreshRequest,
    db: AsyncSession = Depends(get_session),
):
    hashed = hash_refresh_token(req.refreshToken)
    session = (
        await db.execute(select(AdminSession).where(AdminSession.refresh_token_hash == hashed))
    ).scalars().first()
    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    expires_at = session.expires_at
    if expires_at.tzinfo is not None:
        expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
    if utc_now() >= expires_at:
        raise HTTPException(status_code=401, detail="Refresh token expired")

    admin = await db.get(AdminUser, session.admin_user_id)
    if admin is None or not admin.is_active:
        raise HTTPException(status_code=403, detail="Admin account is disabled")

    new_refresh = secrets.token_urlsafe(48)
    session.token_jti = uuid4().hex
    session.refresh_token_hash = hash_refresh_token(new_refresh)
    session.expires_at = utc_now() + timedelta(days=settings.ADMIN_REFRESH_TOKEN_DAYS)
    db.add(session)
    await db.commit()

    access_token = create_admin_access_token(
        admin=admin,
        jti=session.token_jti,
        setup_only=session.setup_only,
        auth_method=session.auth_method,
    )
    return {
        "accessToken": access_token,
        "refreshToken": new_refresh,
        "setupOnly": session.setup_only,
        "admin": serialize_admin_user(admin),
    }


@router.post("/logout")
async def admin_logout(
    http_req: Request,
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
    db: AsyncSession = Depends(get_session),
):
    admin, session = ctx
    session.revoked_at = utc_now()
    db.add(session)
    await record_admin_audit(
        db,
        action="admin_logout",
        resource_type="admin_session",
        resource_id=str(session.id),
        admin=admin,
        ip_address=_client_ip(http_req),
    )
    await db.commit()
    return {"ok": True}


@router.get("/me")
async def admin_me(
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
):
    admin, session = ctx
    return {
        "admin": serialize_admin_user(admin),
        "session": {
            "id": str(session.id),
            "authMethod": session.auth_method,
            "setupOnly": bool(
                session.setup_only
                or admin.must_complete_setup
                or not admin.email
                or not admin.password_hash
            ),
        },
    }


@router.post("/change-password")
async def admin_change_password(
    req: AdminChangePasswordRequest,
    http_req: Request,
    ctx: tuple[AdminUser, AdminSession] = Depends(get_current_admin_session_allow_setup),
    db: AsyncSession = Depends(get_session),
):
    admin, current_session = ctx
    if admin.password_hash and not verify_password(req.currentPassword, admin.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")

    admin.password_hash = hash_password(req.newPassword)
    admin.must_complete_setup = False
    admin.updated_at = utc_now()
    db.add(admin)

    other_sessions = (
        await db.execute(
            select(AdminSession).where(
                AdminSession.admin_user_id == admin.id,
                AdminSession.id != current_session.id,
                AdminSession.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = utc_now()
    for sess in other_sessions:
        sess.revoked_at = now
        db.add(sess)

    await record_admin_audit(
        db,
        action="admin_password_changed",
        resource_type="admin_user",
        resource_id=str(admin.id),
        admin=admin,
        ip_address=_client_ip(http_req),
    )
    await db.commit()
    return {"ok": True}
