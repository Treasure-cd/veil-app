import re
from datetime import date, datetime, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import SettlementTarget
from app.models.user import User, utc_now
from app.models.whatsapp import WhatsAppLink
from app.routers.dependencies import get_current_user
from app.services.email_client import is_email_configured
from app.services.notifications import effective_notification_channel
from app.services.payment import FossaPayError, FossaPayService
from app.services.settlement_accounting import provision_fossapay_wallet_for_entity
from app.services.whatsapp_linking import mask_phone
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


class PayoutPreferencesResponse(BaseModel):
    payout_mode: Literal["immediate", "scheduled"]
    payout_schedule: Optional[Literal["daily", "weekly"]] = None
    payout_min_ngn: int = 0
    last_scheduled_payout_at: Optional[str] = None
    has_procured_wallet: bool = False


class PayoutPreferencesUpdate(BaseModel):
    payout_mode: Literal["immediate", "scheduled"]
    payout_schedule: Optional[Literal["daily", "weekly"]] = None
    payout_min_ngn: int = Field(default=0, ge=0, le=100_000_000)

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.payout_mode == "scheduled" and self.payout_schedule is None:
            self.payout_schedule = "daily"
        if self.payout_mode == "immediate":
            self.payout_schedule = None
        return self


class UserFossaPayProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    first_name: str = Field(alias="firstName", min_length=1, max_length=80)
    last_name: str = Field(alias="lastName", min_length=1, max_length=80)
    middle_name: str | None = Field(default=None, alias="middleName", max_length=80)
    email_address: str = Field(alias="emailAddress", min_length=3, max_length=254)
    mobile_number: str = Field(alias="mobileNumber", min_length=7, max_length=30)
    date_of_birth: date = Field(alias="dateOfBirth")
    address: str = Field(min_length=1, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    country: str = Field(min_length=1, max_length=100)
    consent: bool

    @model_validator(mode="after")
    def validate_profile(self):
        if not self.consent:
            raise ValueError("Consent is required to procure a FossaPay wallet.")
        if not _EMAIL_RE.fullmatch(self.email_address.strip().lower()):
            raise ValueError("Enter a valid email address.")
        for label, val in (
            ("first name", self.first_name),
            ("last name", self.last_name),
            ("middle name", self.middle_name),
        ):
            if val and any(ch.isspace() or ch.isdigit() for ch in val):
                raise ValueError(f"FossaPay {label} must be a single name without spaces or numbers.")
        return self


def _user_wallet_response(user: User) -> dict[str, Any]:
    return {
        "status": user.fossapay_setup_status,
        "wallet_id": user.fossapay_wallet_id,
        "split_code": user.fossapay_split_code,
        "bank_name": user.fossapay_bank_name,
        "bank_code": user.fossapay_bank_code,
        "account_number": user.fossapay_account_number,
        "payout_mode": user.payout_mode,
        "payout_schedule": user.payout_schedule,
    }


@router.get("/payout-preferences", response_model=PayoutPreferencesResponse)
async def get_payout_preferences(current_user: User = Depends(get_current_user)):
    last_ts = (
        current_user.last_scheduled_payout_at.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        if current_user.last_scheduled_payout_at
        else None
    )
    return PayoutPreferencesResponse(
        payout_mode="scheduled" if current_user.payout_mode == "scheduled" else "immediate",
        payout_schedule=current_user.payout_schedule if current_user.payout_schedule in {"daily", "weekly"} else None,
        payout_min_ngn=int(current_user.payout_min_ngn or 0),
        last_scheduled_payout_at=last_ts,
        has_procured_wallet=bool(
            current_user.fossapay_setup_status == "ready" and current_user.fossapay_wallet_id
        ),
    )


@router.patch("/payout-preferences", response_model=PayoutPreferencesResponse)
async def update_payout_preferences(
    payload: PayoutPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    current_user.payout_mode = payload.payout_mode
    current_user.payout_schedule = payload.payout_schedule
    current_user.payout_min_ngn = payload.payout_min_ngn
    current_user.updated_at = utc_now()
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return await get_payout_preferences(current_user)


@router.get("/fossapay-wallet")
async def get_user_fossapay_wallet(current_user: User = Depends(get_current_user)):
    return _user_wallet_response(current_user)


@router.post("/fossapay-wallet")
async def procure_user_fossapay_wallet(
    payload: UserFossaPayProfileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Opt-in FossaPay wallet procurement for any authenticated Veil user (not site-admin only)."""
    user = (
        await db.execute(select(User).where(User.id == current_user.id).with_for_update())
    ).scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.fossapay_setup_status == "ready":
        return _user_wallet_response(user)
    if user.fossapay_setup_status in {
        "creating_customer",
        "creating_wallet",
        "creating_split",
        "configuring_split",
        "activating_split",
        "needs_reconciliation",
    }:
        raise HTTPException(
            status_code=409,
            detail="FossaPay wallet setup needs reconciliation before retrying.",
        )

    profile = payload.model_dump(
        by_alias=True,
        exclude={"consent", "middle_name"},
        exclude_none=True,
    )
    if payload.middle_name:
        profile["middleName"] = payload.middle_name
    profile["dateOfBirth"] = payload.date_of_birth.isoformat()

    await provision_fossapay_wallet_for_entity(
        db,
        entity=user,
        profile=profile,
        wallet_name=f"Veil User {user.email or user.address[:8]}",
        wallet_reference=user.fossapay_wallet_reference or f"veil-user-{user.id}",
        split_name=f"Veil user {user.id}",
        customer_metadata={"veilUserId": str(user.id)},
    )
    return _user_wallet_response(user)


@router.get("/fossapay-wallet/balance")
async def read_user_fossapay_wallet_balance(current_user: User = Depends(get_current_user)):
    if current_user.fossapay_setup_status != "ready" or not current_user.fossapay_wallet_id:
        raise HTTPException(status_code=409, detail="No procured FossaPay wallet is configured yet.")
    try:
        wallet_data = await FossaPayService().get_fiat_wallet(current_user.fossapay_wallet_id)
    except FossaPayError as exc:
        code = exc.status_code if 400 <= exc.status_code < 500 else 502
        raise HTTPException(status_code=code, detail=exc.message) from exc
    raw_bal = (
        wallet_data.get("availableBalance")
        or wallet_data.get("balance")
        or wallet_data.get("currentBalance")
    )
    return {
        "wallet_id": current_user.fossapay_wallet_id,
        "balance": str(raw_bal) if raw_bal is not None else None,
        "currency": wallet_data.get("currency") or "NGN",
        "as_of": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


class NotificationSettingsResponse(BaseModel):
    notification_channel: Literal["whatsapp", "email", "both"]
    has_whatsapp_linked: bool
    whatsapp_phone_masked: Optional[str] = None
    has_email: bool
    email: Optional[str] = None
    email_delivery_configured: bool


class NotificationSettingsUpdate(BaseModel):
    notification_channel: Literal["whatsapp", "email", "both"]


async def _notification_settings_response(
    db: AsyncSession, user: User
) -> NotificationSettingsResponse:
    link = (
        await db.execute(
            select(WhatsAppLink).where(WhatsAppLink.merchant_id == user.id)
        )
    ).scalars().first()
    return NotificationSettingsResponse(
        notification_channel=effective_notification_channel(user),  # type: ignore[arg-type]
        has_whatsapp_linked=link is not None,
        whatsapp_phone_masked=mask_phone(link.phone_e164) if link else None,
        has_email=bool(user.email),
        email=user.email,
        email_delivery_configured=is_email_configured(),
    )


@router.get("/notifications", response_model=NotificationSettingsResponse)
async def get_notification_settings(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    return await _notification_settings_response(db, current_user)


@router.patch("/notifications", response_model=NotificationSettingsResponse)
async def update_notification_settings(
    payload: NotificationSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    current_user.notification_channel = payload.notification_channel
    current_user.updated_at = utc_now()
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return await _notification_settings_response(db, current_user)
