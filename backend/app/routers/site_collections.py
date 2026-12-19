import json
from datetime import date, datetime, time, timezone
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status
from loguru import logger
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field, model_validator
from solders.pubkey import Pubkey
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlmodel import select

from app.models.admin import Refund, RefundRail, RefundReasonCode, RefundStatus
from app.models.payment import PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCategory,
    SiteCollection,
    SiteCollectionInvite,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
    SiteReceiptTemplate,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppLink
from app.routers.dependencies import get_current_user, get_optional_user
from app.services import site_collections as collection_service
from app.services.cloudinary_storage import CloudinaryTellerStorage
from app.services.collection_reports import (
    build_collections_xlsx_workbook,
    list_payer_collection_history,
    query_site_collection_report,
    sanitize_excel_value,
)
from app.services.historical_tellers import (
    review_historical_teller,
    run_ocr_for_submission,
    submit_historical_teller,
)
from app.services.payment import FossaPayError, FossaPayService
from app.services.payment_intents import create_payment_intent
from app.services.receipts import (
    ALLOWED_PLACEHOLDERS,
    DEFAULT_RECEIPT_TEMPLATE,
    render_receipt_html,
    render_receipt_pdf,
    revoke_receipt,
    validate_and_sanitize_receipt_template,
)
from app.services.refunds import create_site_collection_refund, serialize_refund
from app.services.site_memberships import get_site_with_role, record_site_audit
from app.services.sites import get_owned_site
from app.services.whatsapp_collections import notify_site_admins_historical_approved
from core.session import get_session

router = APIRouter(tags=["site collections"])


class FormFieldRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    label: str = Field(min_length=1, max_length=80)
    type: Literal["text", "email", "number", "select", "checkbox"]
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=30)


class CategoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=200)
    sort_order: int = Field(default=0, ge=0, le=1000)


class CategoryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class CollectionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    amount_ngn: int = Field(ge=1, le=1_000_000_000)
    fee_bearer: Literal["customer", "merchant"] = "customer"
    historical_teller_enabled: bool = False
    category_id: UUID | None = None
    visibility: Literal["public", "private"] = "public"
    access_mode: Literal["public", "restricted", "link"] | None = None
    form_fields: list[FormFieldRequest] = Field(default_factory=list, max_length=20)


class CollectionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)
    slug: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    amount_ngn: int | None = Field(default=None, ge=1, le=1_000_000_000)
    fee_bearer: Literal["customer", "merchant"] | None = None
    historical_teller_enabled: bool | None = None
    category_id: UUID | None = None
    visibility: Literal["public", "private"] | None = None
    access_mode: Literal["public", "restricted", "link"] | None = None
    form_fields: list[FormFieldRequest] | None = Field(default=None, max_length=20)


class CollectionInviteCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipients: list[str] = Field(default_factory=list, max_length=100)
    name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    phone_e164: str | None = Field(default=None, max_length=32)
    wallet: str | None = Field(default=None, max_length=64)
    send_notification: bool = True


class SubmissionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any]
    invite_token: str | None = Field(default=None, max_length=128)
    access_token: str | None = Field(default=None, max_length=128)


class FossaPayProfileRequest(BaseModel):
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
    def require_consent(self):
        if not self.consent:
            raise ValueError("Consent is required to send profile details to FossaPay.")
        if not collection_service.EMAIL_PATTERN.fullmatch(self.email_address):
            raise ValueError("Enter a valid email address.")
        for field_name, name in (
            ("first name", self.first_name),
            ("last name", self.last_name),
            ("middle name", self.middle_name),
        ):
            if name and any(character.isspace() or character.isdigit() for character in name):
                raise ValueError(
                    f"FossaPay {field_name} must be a single name without spaces or numbers."
                )
        return self


class TellerReviewRequest(BaseModel):
    decision: Literal["approve", "reject", "request_resubmission"]
    reason: str | None = Field(default=None, max_length=500)
    corrected_fields: dict[str, Any] | None = None


class ReceiptTemplateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    html_template: str = Field(min_length=1, max_length=32768)
    collection_id: UUID | None = None


class ReceiptTemplatePreviewRequest(BaseModel):
    html_template: str = Field(min_length=1, max_length=32768)
    collection_name: str | None = Field(default="Faculty Dues", max_length=80)
    payer_name: str | None = Field(default="Adaeze Okafor", max_length=120)
    payer_reference: str | None = Field(default="CSC/2023/041", max_length=120)
    amount_ngn: int | None = Field(default=5000, ge=1)


class ReceiptRevokeRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


async def _run_background_ocr(
    submission_id: UUID,
    bind: Any,
    raw_bytes: bytes,
) -> None:
    try:
        if isinstance(bind, AsyncEngine):
            factory = async_sessionmaker(bind=bind, class_=AsyncSession, expire_on_commit=False)
        else:
            from core.session import AsyncSessionLocal

            factory = AsyncSessionLocal
        async with factory() as bg_db:
            await run_ocr_for_submission(bg_db, submission_id, raw_bytes=raw_bytes)
    except Exception as exc:
        logger.warning("Background teller OCR skipped/failed for {}: {}", submission_id, exc)


def _collection_response(
    collection: SiteCollection,
    *,
    category: SiteCategory | None = None,
    invite_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": str(collection.id),
        "site_id": str(collection.site_id),
        "category_id": str(collection.category_id) if collection.category_id else None,
        "category_name": category.name if category else None,
        "category_slug": category.slug if category else None,
        "name": collection.name,
        "slug": collection.slug,
        "description": collection.description,
        "amount_ngn": collection.amount_ngn,
        "fee_bearer": collection.fee_bearer,
        "historical_teller_enabled": collection.historical_teller_enabled,
        "visibility": collection.visibility,
        "access_mode": collection.access_mode,
        "share_token": collection.share_token if collection.visibility == "private" else None,
        "invite_count": invite_count,
        "form_fields": collection.form_fields,
        "status": collection.status,
        "created_at": collection.created_at,
        "updated_at": collection.updated_at,
        "published_at": collection.published_at,
    }


def _category_response(category: SiteCategory, *, collection_count: int = 0) -> dict[str, Any]:
    return {
        "id": str(category.id),
        "site_id": str(category.site_id),
        "name": category.name,
        "slug": category.slug,
        "description": category.description,
        "sort_order": category.sort_order,
        "collection_count": collection_count,
        "created_at": category.created_at,
        "updated_at": category.updated_at,
    }


def _invite_response(
    invite: SiteCollectionInvite,
    site: Site,
    collection: SiteCollection,
    intent: PaymentIntent | None = None,
) -> dict[str, Any]:
    effective_status = invite.status
    if effective_status != "revoked" and intent is not None and intent.status in {"funded", "claimed"}:
        effective_status = "paid"
    return {
        "id": str(invite.id),
        "collection_id": str(invite.collection_id),
        "invitee_name": invite.invitee_name,
        "invitee_email": invite.invitee_email,
        "invitee_phone_e164": invite.invitee_phone_e164,
        "invitee_wallet": invite.invitee_wallet,
        "has_account": invite.invitee_user_id is not None,
        "invite_token": invite.invite_token,
        "invite_path": f"/{site.slug}/collections/{collection.slug}?invite={invite.invite_token}",
        "status": effective_status,
        "payment_status": intent.status if intent else None,
        "notified_at": invite.notified_at,
        "paid_at": invite.paid_at,
        "created_at": invite.created_at,
    }


async def _owned_collection(
    db: AsyncSession, current_user: User, site_id: UUID, collection_id: UUID
) -> tuple[Site, SiteCollection]:
    site = await get_owned_site(db, current_user, site_id)
    collection = await collection_service.get_owned_collection(
        db, site, collection_id
    )
    return site, collection


def _fossapay_wallet_response(site: Site) -> dict[str, Any]:
    return {
        "status": site.fossapay_setup_status,
        "bank_name": site.fossapay_bank_name,
        "bank_code": site.fossapay_bank_code,
        "account_number": site.fossapay_account_number,
    }


async def _persist_fossapay_stage(
    db: AsyncSession, site: Site, stage: str
) -> None:
    site.fossapay_setup_status = stage
    site.updated_at = utc_now()
    await db.commit()
    await db.refresh(site)


def _provider_http_error(exc: FossaPayError) -> HTTPException:
    code = exc.status_code if 400 <= exc.status_code < 500 else 502
    return HTTPException(status_code=code, detail=exc.message)


def _paid_intent(intent: PaymentIntent | None) -> bool:
    return intent is not None and intent.status in {"funded", "claimed"}


async def _site_financial_rows(
    db: AsyncSession,
    site: Site,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[list[SiteCollection], dict[UUID, list[tuple[SiteCollectionSubmission, PaymentIntent | None]]]]:
    collections = await collection_service.list_site_collections(db, site)
    if not collections:
        return [], {}
    collection_ids = [collection.id for collection in collections]
    query = (
        select(SiteCollectionSubmission, PaymentIntent)
        .outerjoin(PaymentIntent, PaymentIntent.id == SiteCollectionSubmission.payment_intent_id)
        .where(SiteCollectionSubmission.collection_id.in_(collection_ids))
        .order_by(SiteCollectionSubmission.created_at.desc())
    )
    if start:
        query = query.where(SiteCollectionSubmission.created_at >= start)
    if end:
        query = query.where(SiteCollectionSubmission.created_at < end)
    rows = (await db.execute(query)).all()
    grouped: dict[UUID, list[tuple[SiteCollectionSubmission, PaymentIntent | None]]] = {cid: [] for cid in collection_ids}
    for submission, intent in rows:
        grouped[submission.collection_id].append((submission, intent))
    return collections, grouped


def _excel_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return f'<c t="inlineStr"><is><t>{escape(text)}</t></is></c>'


def _excel_sheet(rows: list[list[Any]]) -> str:
    body = "".join(
        f'<row r="{index}">' + "".join(_excel_cell(value) for value in row) + "</row>"
        for index, row in enumerate(rows, 1)
    )
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>'


def _xlsx_workbook(sheets: list[tuple[str, list[list[Any]]]]) -> bytes:
    workbook = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
    relationships = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    for index, (name, _) in enumerate(sheets, 1):
        workbook += f'<sheet name="{escape(name)}" sheetId="{index}" r:id="rId{index}"/>'
        relationships += f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{index}.xml"/>'
    workbook += '</sheets></workbook>'
    relationships += '</Relationships>'
    content_types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    for index, _ in enumerate(sheets, 1):
        content_types += f'<Override PartName="/xl/worksheets/sheet{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    content_types += '</Types>'
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", relationships)
        for index, (_, rows) in enumerate(sheets, 1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _excel_sheet(rows))
    return output.getvalue()


@router.get("/sites/{site_id}/fossapay-wallet")
async def read_site_fossapay_wallet(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    return _fossapay_wallet_response(site)


@router.get("/sites/{site_id}/fossapay-wallet/balance")
async def read_site_fossapay_wallet_balance(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    if site.fossapay_setup_status != "ready" or not site.fossapay_wallet_id:
        raise HTTPException(status_code=409, detail="Site FossaPay wallet is not configured yet.")
    try:
        wallet_data = await FossaPayService().get_fiat_wallet(site.fossapay_wallet_id)
    except FossaPayError as exc:
        raise _provider_http_error(exc) from exc
    raw_balance = (
        wallet_data.get("availableBalance")
        if wallet_data.get("availableBalance") is not None
        else wallet_data.get("balance")
    )
    return {
        "site_id": str(site.id),
        "wallet_id": site.fossapay_wallet_id,
        "balance": str(raw_balance) if raw_balance is not None else None,
        "currency": wallet_data.get("currency") or "NGN",
        "as_of": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


@router.post("/sites/{site_id}/fossapay-wallet")
async def setup_site_fossapay_wallet(
    site_id: UUID,
    payload: FossaPayProfileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = (
        await db.execute(
            select(Site)
            .where(Site.id == site_id, Site.owner_id == current_user.id)
            .with_for_update()
        )
    ).scalars().first()
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found.")
    if site.fossapay_setup_status == "ready":
        return _fossapay_wallet_response(site)
    if site.fossapay_setup_status in {
        "creating_customer",
        "creating_wallet",
        "creating_split",
        "configuring_split",
        "activating_split",
        "needs_reconciliation",
    }:
        raise HTTPException(
            status_code=409,
            detail="FossaPay setup needs reconciliation before it can be retried.",
        )

    profile = payload.model_dump(
        by_alias=True,
        exclude={"consent", "middle_name"},
        exclude_none=True,
    )
    if payload.middle_name:
        profile["middleName"] = payload.middle_name
    profile["dateOfBirth"] = payload.date_of_birth.isoformat()
    site.fossapay_consent_at = utc_now()
    gateway = FossaPayService()

    if not site.fossapay_customer_id:
        await _persist_fossapay_stage(db, site, "creating_customer")
        try:
            customer = await gateway.create_customer(
                profile=profile,
                metadata={"veilSiteId": str(site.id)},
            )
        except FossaPayError as exc:
            message = exc.message.lower()
            ambiguous = (
                exc.status_code >= 500
                or exc.status_code == 409
                or "duplicate" in message
                or "already" in message
            )
            await _persist_fossapay_stage(
                db, site, "needs_reconciliation" if ambiguous else "not_configured"
            )
            raise _provider_http_error(exc) from exc
        customer_id = customer.get("id")
        if not customer_id:
            await _persist_fossapay_stage(db, site, "needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay did not return a customer ID; reconcile the setup before retrying.",
            )
        site.fossapay_customer_id = str(customer_id)
        await _persist_fossapay_stage(db, site, "customer_created")

    if not site.fossapay_wallet_id:
        if not site.fossapay_wallet_reference:
            site.fossapay_wallet_reference = f"veil-site-{site.id}"
        await _persist_fossapay_stage(db, site, "creating_wallet")
        try:
            wallet = await gateway.create_fiat_wallet(
                customer_id=site.fossapay_customer_id,
                wallet_name=site.name,
                wallet_reference=site.fossapay_wallet_reference,
            )
        except FossaPayError as exc:
            ambiguous = (
                exc.status_code >= 500
                or exc.status_code == 409
                or "already" in exc.message.lower()
                or "duplicate" in exc.message.lower()
            )
            await _persist_fossapay_stage(
                db, site, "needs_reconciliation" if ambiguous else "customer_created"
            )
            raise _provider_http_error(exc) from exc
        wallet_id = wallet.get("walletId")
        account_number = wallet.get("accountNumber")
        bank_name = wallet.get("bankName")
        bank_code = wallet.get("bankCode")
        if not wallet_id or not account_number or not bank_name or not bank_code:
            await _persist_fossapay_stage(db, site, "needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay returned incomplete wallet details; reconcile the setup before retrying.",
            )
        site.fossapay_wallet_id = str(wallet_id)
        site.fossapay_bank_name = str(bank_name)
        site.fossapay_bank_code = str(bank_code)
        site.fossapay_account_number = str(account_number)
        await _persist_fossapay_stage(db, site, "wallet_created")

    if not site.fossapay_split_code:
        await _persist_fossapay_stage(db, site, "creating_split")
        try:
            split = await gateway.create_split(name=f"Veil site {site.id}")
        except FossaPayError as exc:
            message = exc.message.lower()
            ambiguous = (
                exc.status_code >= 500
                or exc.status_code == 409
                or "duplicate" in message
                or "already" in message
            )
            await _persist_fossapay_stage(
                db, site, "needs_reconciliation" if ambiguous else "wallet_created"
            )
            raise _provider_http_error(exc) from exc
        split_code = split.get("splitCode") or split.get("code")
        if not split_code:
            await _persist_fossapay_stage(db, site, "needs_reconciliation")
            raise HTTPException(
                status_code=502,
                detail="FossaPay did not return a split code; reconcile the setup before retrying.",
            )
        site.fossapay_split_code = str(split_code)
        await _persist_fossapay_stage(db, site, "split_created")

    await _persist_fossapay_stage(db, site, "configuring_split")
    try:
        await gateway.add_split_subaccount(
            split_code=site.fossapay_split_code,
            wallet_id=site.fossapay_wallet_id,
            allocation="100",
        )
        await _persist_fossapay_stage(db, site, "activating_split")
        await gateway.activate_split(split_code=site.fossapay_split_code)
    except FossaPayError as exc:
        await _persist_fossapay_stage(db, site, "needs_reconciliation")
        raise _provider_http_error(exc) from exc

    await _persist_fossapay_stage(db, site, "ready")
    return _fossapay_wallet_response(site)


@router.get("/sites/{site_id}/categories")
async def list_categories(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    categories = await collection_service.list_site_categories(db, site.id)
    cols = await collection_service.list_site_collections(db, site)
    counts: dict[UUID, int] = {}
    for c in cols:
        if c.category_id is not None:
            counts[c.category_id] = counts.get(c.category_id, 0) + 1
    return [_category_response(cat, collection_count=counts.get(cat.id, 0)) for cat in categories]


@router.post("/sites/{site_id}/categories", status_code=status.HTTP_201_CREATED)
async def create_category(
    site_id: UUID,
    payload: CategoryCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    category = await collection_service.create_site_category(
        db,
        site,
        name=payload.name,
        description=payload.description,
        sort_order=payload.sort_order,
    )
    await record_site_audit(
        db,
        site_id=site.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="category_created",
        target_type="category",
        target_id=str(category.id),
        details={"name": category.name, "slug": category.slug},
    )
    await db.commit()
    return _category_response(category, collection_count=0)


@router.patch("/sites/{site_id}/categories/{category_id}")
async def update_category(
    site_id: UUID,
    category_id: UUID,
    payload: CategoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    category = await collection_service.update_site_category(
        db,
        site,
        category_id,
        name=payload.name,
        description=payload.description,
        sort_order=payload.sort_order,
    )
    return _category_response(category)


@router.delete("/sites/{site_id}/categories/{category_id}")
async def delete_category(
    site_id: UUID,
    category_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    await collection_service.delete_site_category(db, site, category_id)
    await record_site_audit(
        db,
        site_id=site.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="category_deleted",
        target_type="category",
        target_id=str(category_id),
    )
    await db.commit()
    return {"ok": True}


@router.get("/sites/{site_id}/collections")
async def list_collections(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await get_owned_site(db, current_user, site_id)
    collections = await collection_service.list_site_collections(db, site)
    categories = await collection_service.list_site_categories(db, site.id)
    cats_by_id = {c.id: c for c in categories}
    col_ids = [c.id for c in collections]
    invite_counts: dict[UUID, int] = {}
    if col_ids:
        inv_rows = (
            await db.execute(
                select(SiteCollectionInvite.collection_id).where(
                    SiteCollectionInvite.collection_id.in_(col_ids),
                    SiteCollectionInvite.status != "revoked",
                )
            )
        ).scalars().all()
        for cid in inv_rows:
            invite_counts[cid] = invite_counts.get(cid, 0) + 1
    return [
        _collection_response(
            collection,
            category=cats_by_id.get(collection.category_id) if collection.category_id else None,
            invite_count=invite_counts.get(collection.id, 0),
        )
        for collection in collections
    ]


@router.post(
    "/sites/{site_id}/collections",
    status_code=status.HTTP_201_CREATED,
)
async def create_collection(
    site_id: UUID,
    payload: CollectionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await get_owned_site(db, current_user, site_id)
    fields = [field.model_dump(by_alias=True) for field in payload.form_fields]
    collection = await collection_service.create_collection(
        db,
        site,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        amount_ngn=payload.amount_ngn,
        form_fields=fields,
        fee_bearer=payload.fee_bearer,
        historical_teller_enabled=payload.historical_teller_enabled,
        category_id=payload.category_id,
        visibility=payload.visibility,
        access_mode=payload.access_mode,
    )
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    return _collection_response(collection, category=cat, invite_count=0)


@router.patch("/sites/{site_id}/collections/{collection_id}")
async def update_collection(
    site_id: UUID,
    collection_id: UUID,
    payload: CollectionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    values = payload.model_dump(exclude_unset=True)
    fields = values.pop("form_fields", None)
    audit_details = {
        k: (str(v) if isinstance(v, UUID) else v)
        for k, v in values.items()
    }
    collection = await collection_service.update_collection(
        db,
        site,
        collection,
        form_fields=(
            [field.model_dump() for field in fields] if fields is not None else None
        ),
        **values,
    )
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="collection_updated",
        target_type="collection",
        target_id=str(collection.id),
        details=audit_details,
    )
    await db.commit()
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    inv_rows = (
        await db.execute(
            select(SiteCollectionInvite.id).where(
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.status != "revoked",
            )
        )
    ).all()
    return _collection_response(collection, category=cat, invite_count=len(inv_rows))


@router.post("/sites/{site_id}/collections/{collection_id}/rotate-share-link")
async def rotate_collection_share_link(
    site_id: UUID,
    collection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    if collection.visibility != "private":
        raise HTTPException(
            status_code=409,
            detail="Only private collections have a secret share link.",
        )
    collection = await collection_service.rotate_collection_share_token(db, collection)
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="collection_share_link_rotated",
        target_type="collection",
        target_id=str(collection.id),
    )
    await db.commit()
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    inv_rows = (
        await db.execute(
            select(SiteCollectionInvite.id).where(
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.status != "revoked",
            )
        )
    ).all()
    return _collection_response(collection, category=cat, invite_count=len(inv_rows))


@router.get("/sites/{site_id}/collections/{collection_id}/invites")
async def list_collection_invites(
    site_id: UUID,
    collection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    rows = await collection_service.list_collection_invites(db, collection)
    return [_invite_response(inv, site, collection, intent) for inv, intent in rows]


@router.post(
    "/sites/{site_id}/collections/{collection_id}/invites",
    status_code=status.HTTP_201_CREATED,
)
async def create_collection_invites(
    site_id: UUID,
    collection_id: UUID,
    payload: CollectionInviteCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    parsed_recipients: list[dict[str, str | None]] = []

    if payload.email or payload.phone_e164 or payload.wallet:
        entry: dict[str, str | None] = {
            "name": payload.name,
            "email": None,
            "phone_e164": None,
            "wallet": None,
        }
        if payload.email and payload.email.strip():
            entry["email"] = collection_service.parse_invite_recipient(payload.email)["email"]
        if payload.phone_e164 and payload.phone_e164.strip():
            entry["phone_e164"] = collection_service.parse_invite_recipient(payload.phone_e164)["phone_e164"]
        if payload.wallet and payload.wallet.strip():
            entry["wallet"] = collection_service.parse_invite_recipient(payload.wallet)["wallet"]
        parsed_recipients.append(entry)

    for raw in payload.recipients:
        clean = (raw or "").strip()
        if not clean:
            continue
        parsed = collection_service.parse_invite_recipient(clean)
        parsed["name"] = payload.name if len(payload.recipients) == 1 else None
        parsed_recipients.append(parsed)

    if not parsed_recipients:
        raise HTTPException(
            status_code=422,
            detail="Provide at least one email address, phone number, or wallet address.",
        )

    invites = await collection_service.create_or_update_collection_invites(
        db,
        site=site,
        collection=collection,
        actor=current_user,
        recipients=parsed_recipients,
    )
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="collection_invites_created",
        target_type="collection",
        target_id=str(collection.id),
        details={"count": len(invites)},
    )
    await db.commit()

    notif_stats = {"total": 0, "whatsapp_sent": 0, "email_sent": 0, "failed": 0}
    if payload.send_notification and collection.status == "published":
        from app.services.notifications import notify_private_collection_invites

        notif_stats = await notify_private_collection_invites(
            db, site=site, collection=collection, invites=invites
        )

    return {
        "invites": [_invite_response(inv, site, collection) for inv in invites],
        "notification": notif_stats,
    }


@router.post("/sites/{site_id}/collections/{collection_id}/invites/{invite_id}/resend")
async def resend_collection_invite(
    site_id: UUID,
    collection_id: UUID,
    invite_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    invite = (
        await db.execute(
            select(SiteCollectionInvite).where(
                SiteCollectionInvite.id == invite_id,
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.site_id == site.id,
            )
        )
    ).scalars().first()
    if invite is None or invite.status == "revoked":
        raise HTTPException(status_code=404, detail="Active invitation not found.")
    from app.services.notifications import notify_private_collection_invites

    stats = await notify_private_collection_invites(
        db, site=site, collection=collection, invites=[invite]
    )
    await db.refresh(invite)
    return {
        "invite": _invite_response(invite, site, collection),
        "notification": stats,
    }


@router.delete("/sites/{site_id}/collections/{collection_id}/invites/{invite_id}")
async def revoke_collection_invite(
    site_id: UUID,
    collection_id: UUID,
    invite_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    invite = await collection_service.revoke_collection_invite(
        db, site, collection, invite_id
    )
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="collection_invite_revoked",
        target_type="collection_invite",
        target_id=str(invite.id),
    )
    await db.commit()
    return _invite_response(invite, site, collection)


@router.post("/sites/{site_id}/collections/{collection_id}/publish")
async def publish_collection(
    site_id: UUID,
    collection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(
        db, current_user, site_id, collection_id
    )
    was_published = collection.status == "published"
    collection = await collection_service.set_collection_published(
        db, site, collection, True
    )
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    inv_rows = (
        await db.execute(
            select(SiteCollectionInvite).where(
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.status != "revoked",
            )
        )
    ).scalars().all()
    resp = _collection_response(collection, category=cat, invite_count=len(inv_rows))
    if not was_published:
        if collection.visibility == "private":
            pending_invites = [inv for inv in inv_rows if inv.notified_at is None]
            if pending_invites:
                from app.services.notifications import notify_private_collection_invites

                resp["invite_notification"] = await notify_private_collection_invites(
                    db, site=site, collection=collection, invites=pending_invites
                )
        else:
            from app.services.notifications import notify_site_subscribers_new_collection

            notif_stats = await notify_site_subscribers_new_collection(
                db, site=site, collection=collection
            )
            resp["subscriber_notification"] = notif_stats
    return resp


@router.post("/sites/{site_id}/collections/{collection_id}/unpublish")
async def unpublish_collection(
    site_id: UUID,
    collection_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(
        db, current_user, site_id, collection_id
    )
    collection = await collection_service.set_collection_published(
        db, site, collection, False
    )
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    inv_rows = (
        await db.execute(
            select(SiteCollectionInvite.id).where(
                SiteCollectionInvite.collection_id == collection.id,
                SiteCollectionInvite.status != "revoked",
            )
        )
    ).all()
    return _collection_response(collection, category=cat, invite_count=len(inv_rows))


class SiteCollectionRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rail: Literal["external_manual", "onchain_verified", "fossapay_payout"] = "external_manual"
    reason_code: str = Field(default=RefundReasonCode.DUPLICATE_RAIL_PAYMENT.value, max_length=48)
    reason_note: str = Field(min_length=3, max_length=500)
    amount_ngn: int | None = Field(default=None, ge=1)
    destination_bank_code: str | None = Field(default=None, max_length=64)
    destination_bank_name: str | None = Field(default=None, max_length=199)
    destination_account_number: str | None = Field(default=None, max_length=64)
    destination_account_name: str | None = Field(default=None, max_length=199)
    destination_wallet_address: str | None = Field(default=None, max_length=64)
    tx_signature: str | None = Field(default=None, max_length=128)
    external_reference: str | None = Field(default=None, max_length=128)


@router.get("/sites/{site_id}/collections/{collection_id}/submissions")
async def list_submissions(
    site_id: UUID,
    collection_id: UUID,
    include_refunded: bool = True,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    _, collection = await _owned_collection(
        db, current_user, site_id, collection_id
    )
    submissions = await collection_service.list_collection_submissions(
        db, collection
    )
    intent_ids = [intent.id for _, intent in submissions if intent is not None]
    latest_refund_by_intent: dict[UUID, Refund] = {}
    completed_refund_by_intent: dict[UUID, Refund] = {}
    if intent_ids:
        refund_rows = (
            await db.execute(
                select(Refund)
                .where(
                    Refund.payment_intent_id.in_(intent_ids),
                    Refund.status.notin_(
                        (RefundStatus.REJECTED.value, RefundStatus.FAILED.value)
                    ),
                )
                .order_by(Refund.created_at.desc())
            )
        ).scalars().all()
        for ref in refund_rows:
            if ref.payment_intent_id is None:
                continue
            if ref.payment_intent_id not in latest_refund_by_intent:
                latest_refund_by_intent[ref.payment_intent_id] = ref
            if (
                ref.status == RefundStatus.COMPLETED.value
                and ref.payment_intent_id not in completed_refund_by_intent
            ):
                completed_refund_by_intent[ref.payment_intent_id] = ref

    result = []
    for submission, intent in submissions:
        completed_ref = completed_refund_by_intent.get(intent.id) if intent else None
        active_ref = completed_ref or (latest_refund_by_intent.get(intent.id) if intent else None)
        is_refunded = completed_ref is not None
        if not include_refunded and is_refunded:
            continue
        raw_status = intent.status if intent else "not_created"
        payment_status = "refunded" if is_refunded else raw_status
        result.append(
            {
                "id": str(submission.id),
                "payment_intent_id": str(submission.payment_intent_id)
                if submission.payment_intent_id
                else None,
                "payment_status": payment_status,
                "raw_payment_status": raw_status,
                "payer_name": submission.payer_name,
                "payer_email": submission.payer_email,
                "amount_ngn": int(Decimal(intent.amount_ngn or collection.amount_ngn))
                if intent
                else collection.amount_ngn,
                "paid_via": intent.paid_via if intent else None,
                "refund_id": str(active_ref.id) if active_ref else None,
                "refund_status": active_ref.status if active_ref else None,
                "refund_rail": active_ref.rail if active_ref else None,
                "refund_amount_ngn": active_ref.amount_ngn if active_ref else None,
                "refund_reason_code": active_ref.reason_code if active_ref else None,
                "refund_reason_note": active_ref.reason_note if active_ref else None,
                "refund_reference": (
                    (active_ref.tx_signature or active_ref.external_reference)
                    if active_ref
                    else None
                ),
                "refunded_at": (
                    (active_ref.completed_at or active_ref.created_at)
                    if active_ref
                    else None
                ),
                "responses": submission.response_data,
                "created_at": submission.created_at,
            }
        )
    return result


@router.post(
    "/sites/{site_id}/collections/{collection_id}/submissions/{submission_id}/refund",
    status_code=status.HTTP_201_CREATED,
)
async def refund_collection_submission(
    site_id: UUID,
    collection_id: UUID,
    submission_id: UUID,
    payload: SiteCollectionRefundRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    submission = await db.get(SiteCollectionSubmission, submission_id)
    if submission is None or submission.collection_id != collection.id:
        raise HTTPException(status_code=404, detail="Collection submission not found.")

    refund = await create_site_collection_refund(
        db,
        site=site,
        collection=collection,
        submission=submission,
        actor=current_user,
        rail=payload.rail,
        reason_code=payload.reason_code,
        reason_note=payload.reason_note,
        amount_ngn=payload.amount_ngn,
        destination_bank_code=payload.destination_bank_code,
        destination_bank_name=payload.destination_bank_name,
        destination_account_number=payload.destination_account_number,
        destination_account_name=payload.destination_account_name,
        destination_wallet_address=payload.destination_wallet_address,
        tx_signature=payload.tx_signature,
        external_reference=payload.external_reference,
    )
    return {
        "refund": serialize_refund(refund),
        "submission_status": (
            "refunded"
            if refund.status == RefundStatus.COMPLETED.value
            else "refund_requested"
        ),
    }


def _teller_response(item: HistoricalTellerSubmission) -> dict[str, Any]:
    return {
        "id": str(item.id), "collection_id": str(item.collection_id), "status": item.status,
        "payer_name": item.payer_name, "payer_email": item.payer_email,
        "payer_reference": item.payer_reference or item.claimed_reference,
        "claimed_amount_ngn": item.claimed_amount_ngn, "claimed_paid_at": item.claimed_paid_at,
        "ocr_status": item.ocr_status, "ocr_extracted": item.ocr_extracted_json,
        "ocr_confidence": item.ocr_confidence, "duplicate_flags": item.duplicate_flags,
        "review_reason": item.review_reason, "reviewed_at": item.reviewed_at,
        "created_at": item.created_at, "asset_available": item.asset_deleted_at is None,
    }


@router.post("/sites/{site_id}/collections/{collection_id}/historical-tellers", status_code=status.HTTP_201_CREATED)
async def upload_historical_teller(
    site_id: UUID,
    collection_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    payer_name: str | None = Form(default=None),
    payer_email: str | None = Form(default=None),
    payer_reference: str | None = Form(default=None),
    claimed_amount_ngn: int | None = Form(default=None),
    claimed_paid_at: datetime | None = Form(default=None),
    claimed_bank_name: str | None = Form(default=None),
    claimed_reference: str | None = Form(default=None),
    parent_submission_id: UUID | None = Form(default=None),
    response_data_json: str = Form(default="{}"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await _owned_collection(db, current_user, site_id, collection_id)
    try:
        response_data = json.loads(response_data_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="response_data_json must be valid JSON.") from exc
    data = await file.read()
    teller = await submit_historical_teller(
        db, site=site, collection=collection, file_bytes=data, filename=file.filename,
        submitted_by_user=current_user, payer_name=payer_name, payer_email=payer_email,
        payer_phone_e164=None, payer_reference=payer_reference,
        claimed_amount_ngn=claimed_amount_ngn, claimed_paid_at=claimed_paid_at,
        claimed_bank_name=claimed_bank_name, claimed_reference=claimed_reference,
        response_data=response_data,
        parent_submission_id=parent_submission_id,
    )
    background_tasks.add_task(_run_background_ocr, teller.id, getattr(db, "bind", None), data)
    return _teller_response(teller)


@router.get("/sites/{site_id}/historical-tellers")
async def list_historical_tellers(
    site_id: UUID,
    collection_id: UUID | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    query = select(HistoricalTellerSubmission).where(HistoricalTellerSubmission.site_id == site.id)
    if collection_id:
        query = query.where(HistoricalTellerSubmission.collection_id == collection_id)
    if status_filter and status_filter != "all":
        query = query.where(HistoricalTellerSubmission.status == status_filter)
    rows = (await db.execute(query.order_by(HistoricalTellerSubmission.created_at.desc()))).scalars().all()
    return [_teller_response(row) for row in rows]


@router.get("/sites/{site_id}/historical-tellers/{teller_id}")
async def get_historical_teller_detail(
    site_id: UUID,
    teller_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    teller = await db.get(HistoricalTellerSubmission, teller_id)
    if teller is None or teller.site_id != site.id:
        raise HTTPException(status_code=404, detail="Historical teller not found.")
    receipt = (
        await db.execute(
            select(SiteCollectionReceipt).where(
                SiteCollectionReceipt.historical_submission_id == teller.id
            )
        )
    ).scalars().first()
    return {
        **_teller_response(teller),
        "ocr_raw_text": teller.ocr_raw_text,
        "ocr_error": teller.ocr_error,
        "claimed_bank_name": teller.claimed_bank_name,
        "reviewer_corrected_fields": teller.reviewer_corrected_fields,
        "response_data": teller.response_data,
        "retention_eligible_at": teller.retention_eligible_at,
        "asset_deleted_at": teller.asset_deleted_at,
        "receipt_id": str(receipt.id) if receipt else None,
        "receipt_number": receipt.receipt_number if receipt else None,
    }


@router.get("/sites/{site_id}/historical-tellers/{teller_id}/evidence")
async def stream_historical_teller_evidence(
    site_id: UUID,
    teller_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Stream private Cloudinary evidence strictly to authorized site reviewers; never return public URLs."""
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    teller = await db.get(HistoricalTellerSubmission, teller_id)
    if teller is None or teller.site_id != site.id:
        raise HTTPException(status_code=404, detail="Historical teller not found.")
    if teller.asset_deleted_at is not None or not teller.cloudinary_public_id:
        raise HTTPException(
            status_code=410,
            detail="Evidence asset is no longer retained after post-review retention cleanup.",
        )
    content = await CloudinaryTellerStorage().download_private(
        public_id=teller.cloudinary_public_id,
        resource_type=teller.cloudinary_resource_type or "image",
        delivery_type=teller.cloudinary_delivery_type or "authenticated",
    )
    return Response(
        content=content,
        media_type=teller.detected_mime_type,
        headers={
            "Cache-Control": "no-store, private",
            "Content-Disposition": f'inline; filename="{teller.original_filename or "teller-evidence"}"',
        },
    )


@router.post("/sites/{site_id}/historical-tellers/{teller_id}/review")
async def review_teller(
    site_id: UUID,
    teller_id: UUID,
    payload: TellerReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    teller = await db.get(HistoricalTellerSubmission, teller_id)
    if teller is None or teller.site_id != site.id:
        raise HTTPException(status_code=404, detail="Historical teller not found.")
    prior_status = teller.status
    updated, receipt = await review_historical_teller(
        db, teller=teller, reviewer=current_user, decision=payload.decision,
        reason=payload.reason, corrected_fields=payload.corrected_fields,
    )
    if payload.decision == "approve" and prior_status != "receipt_issued":
        await notify_site_admins_historical_approved(db, updated)
    return {"teller": _teller_response(updated), "receipt_id": str(receipt.id) if receipt else None}


@router.get("/sites/{site_id}/reports/collections")
async def collection_report(
    site_id: UUID,
    collection_id: UUID | None = None,
    status_filter: str | None = None,
    route_filter: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    search_q: str | None = None,
    include_refunded: bool = True,
    page: int = 1,
    page_size: int = 25,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    report = await query_site_collection_report(db, site=site, collection_id=collection_id, status_filter=status_filter, route_filter=route_filter, include_refunded=include_refunded, search_q=search_q, start_dt=datetime.combine(start_date, time.min) if start_date else None, end_dt=datetime.combine(end_date, time.max) if end_date else None, page=max(1, page), page_size=min(max(1, page_size), 100))
    return {"summary": report.summary, "total": report.total_filtered, "page": max(1, page), "page_size": min(max(1, page_size), 100), "include_refunded": include_refunded, "rows": report.rows}


@router.get("/sites/{site_id}/reports/collections.xlsx")
@router.get("/sites/{site_id}/reports/export.xlsx")
async def export_collection_report(
    site_id: UUID,
    collection_id: UUID | None = None,
    status_filter: str | None = None,
    route_filter: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    search_q: str | None = None,
    include_refunded: bool = True,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    report = await query_site_collection_report(db, site=site, collection_id=collection_id, status_filter=status_filter, route_filter=route_filter, include_refunded=include_refunded, search_q=search_q, start_dt=datetime.combine(start_date, time.min) if start_date else None, end_dt=datetime.combine(end_date, time.max) if end_date else None, paginate=False)
    workbook = build_collections_xlsx_workbook(site=site, report=report, include_refunded=include_refunded)
    return Response(content=workbook, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{site.slug}-collections.xlsx"'})


@router.get("/sites/{site_id}/receipt-templates")
async def list_receipt_templates(
    site_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    rows = (
        await db.execute(
            select(SiteReceiptTemplate)
            .where(SiteReceiptTemplate.site_id == site.id)
            .order_by(SiteReceiptTemplate.updated_at.desc())
        )
    ).scalars().all()
    return {
        "placeholders": sorted(ALLOWED_PLACEHOLDERS),
        "default_template": DEFAULT_RECEIPT_TEMPLATE,
        "items": [
            {
                "id": str(t.id),
                "collection_id": str(t.collection_id) if t.collection_id else None,
                "name": t.name,
                "html_template": t.html_template,
                "status": t.status,
                "approved_at": t.approved_at,
                "updated_at": t.updated_at,
            }
            for t in rows
        ],
    }


@router.post("/sites/{site_id}/receipt-templates/preview")
async def preview_receipt_template(
    site_id: UUID,
    payload: ReceiptTemplatePreviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    sanitized = validate_and_sanitize_receipt_template(payload.html_template)
    amount_val = payload.amount_ngn or 5000
    now_str = f"{utc_now():%Y-%m-%d %H:%M UTC}"
    rendered = render_receipt_html(
        sanitized,
        {
            "site_name": site.name,
            "collection_name": payload.collection_name or "Faculty Dues",
            "receipt_number": f"RCP-{site.slug[:6].upper()}-PREVIEW",
            "amount": f"NGN {amount_val:,}",
            "amount_ngn": str(amount_val),
            "currency": "NGN",
            "paid_at": now_str,
            "payment_route": "FossaPay Bank Transfer",
            "payer_name": payload.payer_name or "Adaeze Okafor",
            "payer_reference": payload.payer_reference or "CSC/2023/041",
            "payer_email": "payer@example.com",
            "student_name": payload.payer_name or "Adaeze Okafor",
            "student_id": payload.payer_reference or "CSC/2023/041",
            "issued_at": now_str,
        },
    )
    return {"sanitized_template": sanitized, "rendered_html": rendered}


@router.post("/sites/{site_id}/receipt-templates", status_code=status.HTTP_201_CREATED)
async def create_receipt_template(
    site_id: UUID,
    payload: ReceiptTemplateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    if payload.collection_id is not None:
        await collection_service.get_owned_collection(db, site, payload.collection_id)
    safe_html = validate_and_sanitize_receipt_template(payload.html_template)
    template = SiteReceiptTemplate(
        site_id=site.id,
        collection_id=payload.collection_id,
        name=payload.name.strip(),
        html_template=safe_html,
        created_by_user_id=current_user.id,
    )
    db.add(template)
    await db.flush()
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=payload.collection_id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="receipt_template_created",
        target_type="receipt_template",
        target_id=str(template.id),
    )
    await db.commit()
    await db.refresh(template)
    return {
        "id": str(template.id),
        "collection_id": str(template.collection_id) if template.collection_id else None,
        "name": template.name,
        "html_template": template.html_template,
        "status": template.status,
    }


@router.post("/sites/{site_id}/receipt-templates/{template_id}/approve")
async def approve_receipt_template(
    site_id: UUID,
    template_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    template = await db.get(SiteReceiptTemplate, template_id)
    if template is None or template.site_id != site.id:
        raise HTTPException(status_code=404, detail="Receipt template not found.")
    template.status = "approved"
    template.approved_by_user_id = current_user.id
    template.approved_at = utc_now()
    template.updated_at = utc_now()
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=template.collection_id,
        actor_type="user",
        actor_id=str(current_user.id),
        action="receipt_template_approved",
        target_type="receipt_template",
        target_id=str(template.id),
    )
    await db.commit()
    return {"id": str(template.id), "status": template.status, "approved_at": template.approved_at}


@router.get("/sites/{site_id}/receipts")
async def list_site_receipts(
    site_id: UUID,
    collection_id: UUID | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    query = select(SiteCollectionReceipt).where(SiteCollectionReceipt.site_id == site.id)
    if collection_id:
        query = query.where(SiteCollectionReceipt.collection_id == collection_id)
    rows = (await db.execute(query.order_by(SiteCollectionReceipt.issued_at.desc()))).scalars().all()
    return [
        {
            "id": str(r.id),
            "receipt_number": r.receipt_number,
            "collection_id": str(r.collection_id),
            "source_type": r.source_type,
            "status": r.status,
            "payer_name": r.payer_name,
            "payer_reference": r.payer_reference,
            "amount_ngn": r.amount_ngn,
            "paid_at": r.paid_at,
            "issued_at": r.issued_at,
            "revoked_reason": r.revoked_reason,
        }
        for r in rows
    ]


@router.get("/sites/{site_id}/receipts/{receipt_id}.pdf")
async def download_receipt(
    site_id: UUID,
    receipt_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    receipt = await db.get(SiteCollectionReceipt, receipt_id)
    if receipt is None or receipt.site_id != site.id:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    collection = await db.get(SiteCollection, receipt.collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Receipt collection not found.")
    pdf = render_receipt_pdf(receipt, site, collection)
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{receipt.receipt_number}.pdf"'})


@router.get("/sites/{site_id}/receipts/{receipt_id}")
async def get_site_receipt_detail(
    site_id: UUID,
    receipt_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    receipt = await db.get(SiteCollectionReceipt, receipt_id)
    if receipt is None or receipt.site_id != site.id:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    return {
        "id": str(receipt.id),
        "receipt_number": receipt.receipt_number,
        "status": receipt.status,
        "source_type": receipt.source_type,
        "amount_ngn": receipt.amount_ngn,
        "payer_name": receipt.payer_name,
        "payer_reference": receipt.payer_reference,
        "paid_at": receipt.paid_at,
        "issued_at": receipt.issued_at,
        "revoked_reason": receipt.revoked_reason,
        "rendered_html": receipt.rendered_html,
    }


@router.post("/sites/{site_id}/receipts/{receipt_id}/revoke")
async def revoke_site_receipt(
    site_id: UUID,
    receipt_id: UUID,
    payload: ReceiptRevokeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    receipt = await db.get(SiteCollectionReceipt, receipt_id)
    if receipt is None or receipt.site_id != site.id:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    updated = await revoke_receipt(db, receipt=receipt, actor=current_user, reason=payload.reason)
    return {"id": str(updated.id), "receipt_number": updated.receipt_number, "status": updated.status, "revoked_reason": updated.revoked_reason}


@router.get("/sites/{site_id}/financials")
async def site_financials(
    site_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site = await get_owned_site(db, current_user, site_id)
    start = datetime.combine(start_date, time.min, tzinfo=timezone.utc).replace(tzinfo=None) if start_date else None
    end = datetime.combine(end_date, time.min, tzinfo=timezone.utc).replace(tzinfo=None) if end_date else None
    if start and end and end <= start:
        raise HTTPException(status_code=400, detail="end_date must be after start_date")
    collections, grouped = await _site_financial_rows(db, site, start, end)
    detail = []
    total_received = 0
    total_submissions = 0
    highest = None
    for collection in collections:
        rows = grouped[collection.id]
        received = sum(Decimal(intent.amount_ngn or collection.amount_ngn) for _, intent in rows if _paid_intent(intent))
        paid_count = sum(1 for _, intent in rows if _paid_intent(intent))
        total_received += int(received)
        total_submissions += len(rows)
        item = {
            "id": str(collection.id), "name": collection.name, "slug": collection.slug,
            "amount_ngn": collection.amount_ngn, "has_form": bool(collection.form_fields),
            "form_fields": len(collection.form_fields), "submissions": len(rows),
            "paid_count": paid_count, "received_ngn": str(received),
            "conversion_rate": round((paid_count / len(rows)) * 100, 1) if rows else 0,
        }
        detail.append(item)
        if highest is None or received > Decimal(highest["received_ngn"]):
            highest = item
    return {
        "site_id": str(site.id), "site_name": site.name,
        "period": {"start": start_date.isoformat() if start_date else None, "end": end_date.isoformat() if end_date else None},
        "total_received_ngn": str(total_received), "total_submissions": total_submissions,
        "paid_submissions": sum(item["paid_count"] for item in detail),
        "highest_collection": highest, "collections": detail,
    }


@router.get("/sites/{site_id}/financials/export.xlsx")
async def export_site_financials(
    site_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    site, _ = await get_site_with_role(db, current_user, site_id, required_role="site_admin")
    start = datetime.combine(start_date, time.min).replace(tzinfo=None) if start_date else None
    end = datetime.combine(end_date, time.min).replace(tzinfo=None) if end_date else None
    collections, grouped = await _site_financial_rows(db, site, start, end)

    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Collection", "Amount (NGN)", "Form", "Submissions", "Paid", "Received (NGN)", "Conversion"])

    ws_sub = wb.create_sheet(title="Submissions")
    field_defs: list[tuple[str, str]] = []
    seen_field_ids: set[str] = set()
    for collection in collections:
        for field in collection.form_fields:
            fid = str(field.get("id") or "")
            label = str(field.get("label") or fid)
            if fid and fid not in seen_field_ids:
                seen_field_ids.add(fid)
                field_defs.append((fid, label))

    ws_sub.append(
        ["Collection", "Submitted at (UTC)", "Payment status", "Amount (NGN)", "Payment ID"]
        + [sanitize_excel_value(label) for _, label in field_defs]
    )

    for collection in collections:
        rows = grouped[collection.id]
        paid = [intent for _, intent in rows if _paid_intent(intent)]
        received = sum(Decimal(intent.amount_ngn or collection.amount_ngn) for intent in paid)
        ws_sum.append([
            sanitize_excel_value(collection.name),
            collection.amount_ngn,
            "Yes" if collection.form_fields else "No",
            len(rows),
            len(paid),
            int(received),
            f"{(len(paid) / len(rows) * 100):.1f}%" if rows else "0%",
        ])
        for submission, intent in rows:
            base_row = [
                sanitize_excel_value(collection.name),
                submission.created_at.isoformat(),
                intent.status if intent else "not_created",
                int(Decimal(intent.amount_ngn or collection.amount_ngn)) if intent else collection.amount_ngn,
                str(intent.id) if intent else "",
            ]
            for fid, _ in field_defs:
                val = submission.response_data.get(fid, "")
                base_row.append("Yes" if val is True else ("No" if val is False else sanitize_excel_value(val)))
            ws_sub.append(base_row)

    out = BytesIO()
    wb.save(out)
    filename = f"{site.slug}-financials.xlsx"
    return Response(
        content=out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _find_collection_for_public_historical(
    db: AsyncSession, site_slug: str, collection_slug: str
) -> tuple[Site, SiteCollection]:
    """Resolve a collection for historical upload regardless of site live/wallet status when enabled."""
    row = (
        await db.execute(
            select(Site, SiteCollection)
            .join(SiteCollection, SiteCollection.site_id == Site.id)
            .where(Site.slug == site_slug, SiteCollection.slug == collection_slug)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    site, collection = row[0], row[1]
    if not collection.historical_teller_enabled:
        raise HTTPException(
            status_code=403,
            detail="Historical teller submission is not enabled for this collection.",
        )
    return site, collection


@router.get("/public/sites/{site_slug}/collections/{collection_slug}")
async def read_public_collection(
    site_slug: str,
    collection_slug: str,
    invite: str | None = None,
    access: str | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    row = (
        await db.execute(
            select(Site, SiteCollection)
            .join(SiteCollection, SiteCollection.site_id == Site.id)
            .where(Site.slug == site_slug, SiteCollection.slug == collection_slug)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    site, collection = row[0], row[1]
    online_ready = collection.status == "published" and site.fossapay_setup_status == "ready"
    if not online_ready and not collection.historical_teller_enabled:
        raise HTTPException(status_code=404, detail="Collection not found.")

    access_via, matched_invite = await collection_service.authorize_collection_access(
        db,
        site=site,
        collection=collection,
        current_user=current_user,
        invite_token=invite,
        access_token=access,
    )
    cat = await db.get(SiteCategory, collection.category_id) if collection.category_id else None
    return {
        "site_name": site.name,
        "site_slug": site.slug,
        "site_logo_url": site.logo_url,
        "site_status": site.status,
        "name": collection.name,
        "slug": collection.slug,
        "description": collection.description,
        "amount_ngn": collection.amount_ngn,
        "fee_bearer": collection.fee_bearer,
        "category_id": str(cat.id) if cat else None,
        "category_name": cat.name if cat else None,
        "category_slug": cat.slug if cat else None,
        "visibility": collection.visibility,
        "access_mode": collection.access_mode,
        "access_via": access_via,
        "invitee_name": matched_invite.invitee_name if matched_invite else None,
        "invitee_email": matched_invite.invitee_email if matched_invite else None,
        "historical_teller_enabled": collection.historical_teller_enabled,
        "online_checkout_ready": online_ready,
        "form_fields": collection.form_fields,
    }


@router.post(
    "/public/sites/{site_slug}/collections/{collection_slug}/submissions",
    status_code=status.HTTP_201_CREATED,
)
async def submit_collection_form(
    site_slug: str,
    collection_slug: str,
    payload: SubmissionCreateRequest,
    invite: str | None = None,
    access: str | None = None,
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    site, collection = await collection_service.get_public_collection(
        db, site_slug, collection_slug
    )
    _, matched_invite = await collection_service.authorize_collection_access(
        db,
        site=site,
        collection=collection,
        current_user=current_user,
        invite_token=invite or payload.invite_token,
        access_token=access or payload.access_token,
    )
    response_data = collection_service.validate_form_responses(
        collection.form_fields, payload.values
    )
    if site.fossapay_setup_status != "ready" or not site.fossapay_split_code:
        raise HTTPException(
            status_code=409,
            detail="This collection is not connected to its FossaPay wallet.",
        )
    owner = await db.get(User, site.owner_id)
    if owner is None:
        raise HTTPException(status_code=404, detail="Collection owner not found.")

    recipient_address = owner.address
    try:
        Pubkey.from_string(recipient_address)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="The collection owner must finish payment setup before accepting payments.",
        ) from exc

    payer_name = None
    for key in ("full_name", "student_name", "name"):
        if isinstance(response_data.get(key), str) and response_data[key].strip():
            payer_name = response_data[key].strip()[:120]
            break
    if not payer_name and matched_invite and matched_invite.invitee_name:
        payer_name = matched_invite.invitee_name
    payer_email = (
        response_data["email"].strip().lower()
        if isinstance(response_data.get("email"), str) and response_data["email"].strip()
        else (
            current_user.email
            if current_user and current_user.email
            else (matched_invite.invitee_email if matched_invite else None)
        )
    )
    payer_phone = matched_invite.invitee_phone_e164 if matched_invite else None

    submission = SiteCollectionSubmission(
        collection_id=collection.id,
        user_id=current_user.id if current_user else (matched_invite.invitee_user_id if matched_invite else None),
        payer_name=payer_name,
        payer_email=payer_email,
        payer_phone_e164=payer_phone,
        source="web",
        fee_bearer=collection.fee_bearer,
        response_data=response_data,
    )
    db.add(submission)
    await db.flush()
    intent: PaymentIntent = await create_payment_intent(
        db=db,
        user_id=owner.id,
        recipient_address=recipient_address,
        amount_ngn=Decimal(collection.amount_ngn),
        merchant_ref=f"site-collection:{collection.id}:{submission.id}",
        token="USDC",
        memo=collection.name,
        source="site_collection",
        receive_mode="public",
        settlement_target="crypto",
        site_collection_id=collection.id,
        commit=False,
    )
    submission.payment_intent_id = intent.id
    if matched_invite is not None:
        matched_invite.submission_id = submission.id
        matched_invite.updated_at = utc_now()
        db.add(matched_invite)
    await db.commit()
    await db.refresh(submission)
    return {
        "payment_intent_id": str(intent.id),
        "checkout_url": f"/pay/{intent.id}",
    }


@router.post(
    "/public/sites/{site_slug}/collections/{collection_slug}/historical-tellers",
    status_code=status.HTTP_201_CREATED,
)
async def submit_public_historical_teller(
    site_slug: str,
    collection_slug: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    invite: str | None = None,
    access: str | None = None,
    payer_name: str | None = Form(default=None),
    payer_email: str | None = Form(default=None),
    payer_reference: str | None = Form(default=None),
    claimed_amount_ngn: int | None = Form(default=None),
    claimed_paid_at: datetime | None = Form(default=None),
    claimed_bank_name: str | None = Form(default=None),
    claimed_reference: str | None = Form(default=None),
    parent_submission_id: UUID | None = Form(default=None),
    response_data_json: str = Form(default="{}"),
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_session),
):
    """Historical (pre-Site) bank teller upload endpoint when enabled for a collection."""
    site, collection = await _find_collection_for_public_historical(db, site_slug, collection_slug)
    await collection_service.authorize_collection_access(
        db,
        site=site,
        collection=collection,
        current_user=current_user,
        invite_token=invite,
        access_token=access,
    )
    try:
        response_data = json.loads(response_data_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="response_data_json must be valid JSON.") from exc
    data = await file.read()
    teller = await submit_historical_teller(
        db,
        site=site,
        collection=collection,
        file_bytes=data,
        filename=file.filename,
        submitted_by_user=current_user,
        payer_name=payer_name,
        payer_email=payer_email,
        payer_phone_e164=None,
        payer_reference=payer_reference,
        claimed_amount_ngn=claimed_amount_ngn,
        claimed_paid_at=claimed_paid_at,
        claimed_bank_name=claimed_bank_name,
        claimed_reference=claimed_reference,
        response_data=response_data,
        parent_submission_id=parent_submission_id,
    )
    background_tasks.add_task(_run_background_ocr, teller.id, getattr(db, "bind", None), data)
    return _teller_response(teller)


async def _ensure_payer_owns_receipt(
    db: AsyncSession, receipt: SiteCollectionReceipt, user: User
) -> None:
    if receipt.payer_user_id == user.id:
        return
    if user.email and receipt.payer_email and receipt.payer_email.lower() == user.email.lower():
        return
    if receipt.payer_phone_e164:
        linked = (
            await db.execute(
                select(WhatsAppLink.id).where(
                    WhatsAppLink.merchant_id == user.id,
                    WhatsAppLink.phone_e164 == receipt.payer_phone_e164,
                )
            )
        ).first()
        if linked is not None:
            return
    raise HTTPException(status_code=404, detail="Receipt not found.")


@router.get("/me/collections")
async def read_my_collections(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    return await list_payer_collection_history(db, user=current_user)


@router.get("/me/invited-collections")
async def read_my_invited_collections(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    return await collection_service.list_user_invited_collections(db, current_user)


@router.get("/me/receipts/{receipt_id}.pdf")
async def download_my_receipt_pdf(
    receipt_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    receipt = await db.get(SiteCollectionReceipt, receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    await _ensure_payer_owns_receipt(db, receipt, current_user)
    site = await db.get(Site, receipt.site_id)
    collection = await db.get(SiteCollection, receipt.collection_id)
    if site is None or collection is None:
        raise HTTPException(status_code=404, detail="Receipt collection not found.")
    pdf = render_receipt_pdf(receipt, site, collection)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{receipt.receipt_number}.pdf"'},
    )


@router.get("/me/receipts/{receipt_id}")
async def read_my_receipt(
    receipt_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    receipt = await db.get(SiteCollectionReceipt, receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    await _ensure_payer_owns_receipt(db, receipt, current_user)
    return {
        "id": str(receipt.id),
        "receipt_number": receipt.receipt_number,
        "status": receipt.status,
        "source_type": receipt.source_type,
        "amount_ngn": receipt.amount_ngn,
        "payer_name": receipt.payer_name,
        "payer_reference": receipt.payer_reference,
        "paid_at": receipt.paid_at,
        "issued_at": receipt.issued_at,
        "revoked_reason": receipt.revoked_reason,
        "rendered_html": receipt.rendered_html,
    }
