import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional
from urllib.parse import quote
from uuid import UUID, uuid4

import base58
import jwt
import nacl.signing
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.admin import AdminAuditLog, AdminRole, AdminSession, AdminUser, utc_now
from core.config import settings
from core.request_context import get_request_id

ADMIN_JWT_ISSUER = "veil-admin"
ADMIN_JWT_AUDIENCE = "veil-admin"
ADMIN_WALLET_LOGIN_PREFIX = "Sign this message to login to Veil Admin: "

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash an admin password with scrypt and a random 16-byte salt."""
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters long.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${digest_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify an admin password against a stored scrypt hash."""
    if not password or not stored_hash:
        return False
    try:
        algo, n_s, r_s, p_s, salt_b64, digest_b64 = stored_hash.split("$", 5)
        if algo != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _fernet() -> Fernet:
    key_bytes = hashlib.sha256(
        f"veil-admin-totp:{settings.effective_admin_jwt_secret}".encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def generate_totp_secret() -> str:
    """Generate a 160-bit base32 secret compatible with Google Authenticator / Authy."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def encrypt_totp_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_totp_secret(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return None


def totp_provisioning_uri(secret: str, account_label: str, issuer: str = "Veil Admin") -> str:
    encoded_issuer = quote(issuer, safe="")
    encoded_label = quote(f"{issuer}:{account_label}", safe="")
    return (
        f"otpauth://totp/{encoded_label}"
        f"?secret={secret}&issuer={encoded_issuer}&algorithm=SHA1&digits=6&period=30"
    )


def _hotp_code(secret: str, counter: int, digits: int = 6) -> str:
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10**digits)).zfill(digits)


def verify_totp_code(secret: str, code: str, *, window: int = 1, now_ts: int | None = None) -> bool:
    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != 6:
        return False
    ts = int(time.time()) if now_ts is None else now_ts
    step = ts // 30
    for delta in range(-window, window + 1):
        if hmac.compare_digest(_hotp_code(secret, step + delta), cleaned):
            return True
    return False


def verify_admin_solana_signature(public_key_b58: str, signature_b58: str, message: str) -> bool:
    try:
        pub_key_bytes = base58.b58decode(public_key_b58)
        sig_bytes = base58.b58decode(signature_b58)
        verify_key = nacl.signing.VerifyKey(pub_key_bytes)
        verify_key.verify(message.encode("utf-8"), sig_bytes)
        return True
    except Exception:
        return False


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_admin_access_token(
    *,
    admin: AdminUser,
    jti: str,
    setup_only: bool,
    auth_method: str,
    expires_minutes: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    ttl = expires_minutes or settings.ADMIN_ACCESS_TOKEN_MINUTES
    payload = {
        "sub": str(admin.id),
        "jti": jti,
        "role": admin.role,
        "setup_only": setup_only,
        "auth_method": auth_method,
        "iss": ADMIN_JWT_ISSUER,
        "aud": ADMIN_JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, settings.effective_admin_jwt_secret, algorithm="HS256")


def decode_admin_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        settings.effective_admin_jwt_secret,
        algorithms=["HS256"],
        audience=ADMIN_JWT_AUDIENCE,
        issuer=ADMIN_JWT_ISSUER,
    )


def create_admin_mfa_token(admin_id: UUID, auth_method: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(admin_id),
        "purpose": "mfa_challenge",
        "auth_method": auth_method,
        "iss": ADMIN_JWT_ISSUER,
        "aud": ADMIN_JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    return jwt.encode(payload, settings.effective_admin_jwt_secret, algorithm="HS256")


def decode_admin_mfa_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        settings.effective_admin_jwt_secret,
        algorithms=["HS256"],
        audience=ADMIN_JWT_AUDIENCE,
        issuer=ADMIN_JWT_ISSUER,
    )
    if payload.get("purpose") != "mfa_challenge":
        raise jwt.InvalidTokenError("Invalid MFA challenge token")
    return payload


async def create_admin_session(
    db: AsyncSession,
    *,
    admin: AdminUser,
    auth_method: str,
    setup_only: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str, AdminSession]:
    jti = uuid4().hex
    raw_refresh = secrets.token_urlsafe(48)
    expires_at = utc_now() + timedelta(days=settings.ADMIN_REFRESH_TOKEN_DAYS)
    session = AdminSession(
        admin_user_id=admin.id,
        token_jti=jti,
        refresh_token_hash=hash_refresh_token(raw_refresh),
        auth_method=auth_method,
        setup_only=setup_only,
        ip_address=ip_address,
        user_agent=user_agent[:512] if user_agent else None,
        expires_at=expires_at,
    )
    db.add(session)
    admin.last_login_at = utc_now()
    admin.failed_login_attempts = 0
    admin.locked_until = None
    admin.updated_at = utc_now()
    db.add(admin)
    await db.commit()
    await db.refresh(session)
    access_token = create_admin_access_token(
        admin=admin,
        jti=jti,
        setup_only=setup_only,
        auth_method=auth_method,
    )
    return access_token, raw_refresh, session


async def record_admin_audit(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    admin: AdminUser | None = None,
    reason: str | None = None,
    ip_address: str | None = None,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    status: str = "ok",
    commit: bool = False,
) -> AdminAuditLog:
    entry = AdminAuditLog(
        admin_user_id=admin.id if admin else None,
        admin_email=admin.email if admin else None,
        admin_role=admin.role if admin else None,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        reason=reason[:500] if reason else None,
        request_id=get_request_id(),
        ip_address=ip_address,
        before_json=json.dumps(before, default=str)[:4000] if before is not None else None,
        after_json=json.dumps(after, default=str)[:4000] if after is not None else None,
        status=status,
    )
    db.add(entry)
    if commit:
        await db.commit()
        await db.refresh(entry)
    return entry


def serialize_admin_user(admin: AdminUser) -> dict[str, Any]:
    return {
        "id": str(admin.id),
        "email": admin.email,
        "fullName": admin.full_name,
        "walletAddress": admin.wallet_address,
        "role": admin.role,
        "totpEnabled": bool(admin.totp_enabled),
        "isActive": bool(admin.is_active),
        "mustCompleteSetup": bool(admin.must_complete_setup or not admin.email or not admin.password_hash),
        "lastLoginAt": (
            admin.last_login_at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
            if admin.last_login_at
            else None
        ),
        "createdAt": admin.created_at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
        "updatedAt": admin.updated_at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"),
    }


async def seed_admin_wallets(
    db: AsyncSession,
    wallets: list[str],
    *,
    role: str = AdminRole.SUPER_ADMIN.value,
) -> list[AdminUser]:
    """Idempotently ensure each configured wallet exists in admin_users."""
    seeded: list[AdminUser] = []
    for raw_wallet in wallets:
        wallet = raw_wallet.strip()
        if not wallet:
            continue
        existing = (
            await db.execute(select(AdminUser).where(AdminUser.wallet_address == wallet))
        ).scalars().first()
        if existing is None:
            admin = AdminUser(
                wallet_address=wallet,
                role=role,
                is_active=True,
                must_complete_setup=True,
            )
            db.add(admin)
            await db.flush()
            seeded.append(admin)
        else:
            if not existing.is_active:
                existing.is_active = True
                existing.updated_at = utc_now()
                db.add(existing)
            seeded.append(existing)
    await db.commit()
    for admin in seeded:
        await db.refresh(admin)
    return seeded


async def create_or_update_admin_user(
    db: AsyncSession,
    *,
    email: str | None = None,
    password: str | None = None,
    full_name: str | None = None,
    wallet_address: str | None = None,
    role: str = AdminRole.SUPER_ADMIN.value,
) -> AdminUser:
    """Create or update an AdminUser record via CLI or bootstrap."""
    normalized_email = email.strip().lower() if email and email.strip() else None
    normalized_wallet = wallet_address.strip() if wallet_address and wallet_address.strip() else None
    if not normalized_email and not normalized_wallet:
        raise ValueError("Provide at least an email or a wallet_address.")

    existing: AdminUser | None = None
    if normalized_email:
        existing = (
            await db.execute(select(AdminUser).where(AdminUser.email == normalized_email))
        ).scalars().first()
    if existing is None and normalized_wallet:
        existing = (
            await db.execute(select(AdminUser).where(AdminUser.wallet_address == normalized_wallet))
        ).scalars().first()

    pw_hash = hash_password(password) if password else None
    if existing is None:
        admin = AdminUser(
            email=normalized_email,
            full_name=full_name.strip() if full_name else None,
            wallet_address=normalized_wallet,
            password_hash=pw_hash,
            role=role,
            is_active=True,
            must_complete_setup=not (normalized_email and pw_hash),
        )
        db.add(admin)
    else:
        if normalized_email:
            existing.email = normalized_email
        if full_name:
            existing.full_name = full_name.strip()
        if normalized_wallet:
            existing.wallet_address = normalized_wallet
        if pw_hash:
            existing.password_hash = pw_hash
        existing.role = role
        existing.is_active = True
        existing.must_complete_setup = not (existing.email and existing.password_hash)
        existing.updated_at = utc_now()
        admin = existing
        db.add(admin)

    await db.commit()
    await db.refresh(admin)
    return admin


async def bootstrap_admin_from_env(db: AsyncSession) -> None:
    """Optional first-boot bootstrap when admin_users table is empty."""
    any_admin = (await db.execute(select(AdminUser.id).limit(1))).first()
    if any_admin is not None:
        return
    email = (settings.ADMIN_BOOTSTRAP_EMAIL or "").strip().lower()
    password = settings.ADMIN_BOOTSTRAP_PASSWORD or ""
    if email and password:
        await create_or_update_admin_user(
            db,
            email=email,
            password=password,
            full_name="Bootstrap Admin",
            role=AdminRole.SUPER_ADMIN.value,
        )
