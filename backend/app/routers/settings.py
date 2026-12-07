import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import SettlementTarget
from app.models.user import User, utc_now
from app.routers.dependencies import get_current_user
from core.session import get_session

router = APIRouter(prefix="/settings", tags=["settings"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SettlementSettingsResponse(BaseModel):
    default_target: Literal["crypto", "fiat"]
    is_explicit: bool


class SettlementSettingsUpdate(BaseModel):
    default_target: Literal["crypto", "fiat"]


class ProfileSettingsResponse(BaseModel):
    email: Optional[str] = None


class ProfileSettingsUpdate(BaseModel):
    email: Optional[str] = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        trimmed = value.strip().lower()
        if not _EMAIL_RE.fullmatch(trimmed):
            raise ValueError("Enter a valid email address.")
        return trimmed


def effective_settlement_target(user: User) -> str:
    if user.default_settlement_target in {
        SettlementTarget.CRYPTO.value,
        SettlementTarget.FIAT.value,
    }:
        return user.default_settlement_target
    return SettlementTarget.FIAT.value if user.address.startswith("whatsapp:") else SettlementTarget.CRYPTO.value


@router.get("/settlement", response_model=SettlementSettingsResponse)
async def get_settlement_settings(current_user: User = Depends(get_current_user)):
    return SettlementSettingsResponse(
        default_target=effective_settlement_target(current_user),
        is_explicit=current_user.default_settlement_target is not None,
    )


@router.patch("/settlement", response_model=SettlementSettingsResponse)
async def update_settlement_settings(
    payload: SettlementSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    if payload.default_target not in {SettlementTarget.CRYPTO.value, SettlementTarget.FIAT.value}:
        raise HTTPException(status_code=422, detail="Unsupported settlement target")
    current_user.default_settlement_target = payload.default_target
    await db.commit()
    return SettlementSettingsResponse(default_target=payload.default_target, is_explicit=True)


@router.get("/profile", response_model=ProfileSettingsResponse)
async def get_profile_settings(current_user: User = Depends(get_current_user)):
    return ProfileSettingsResponse(email=current_user.email)


@router.patch("/profile", response_model=ProfileSettingsResponse)
async def update_profile_settings(
    payload: ProfileSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    if payload.email is not None:
        existing = (
            await db.execute(
                select(User).where(
                    User.email == payload.email,
                    User.id != current_user.id,
                )
            )
        ).scalars().first()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail="This email address is already linked to another account.",
            )
    current_user.email = payload.email
    current_user.updated_at = utc_now()
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return ProfileSettingsResponse(email=current_user.email)
