import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import MerchantBankAccount, PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import SiteCollection, SiteCollectionSubmission
from app.models.user import User

MAX_FORM_FIELDS = 20
MAX_OPTIONS = 30
MAX_RESPONSE_BYTES = 16 * 1024
FIELD_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,39}\Z")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+\Z")
FIELD_TYPES = frozenset({"text", "email", "number", "select", "checkbox"})


def normalize_collection_slug(value: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", value.strip())
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")[:48].rstrip("-")
    if not slug:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a collection name that can be used as a URL.",
        )
    return slug


def validate_form_fields(fields: Any) -> list[dict[str, Any]]:
    if not isinstance(fields, list) or len(fields) > MAX_FORM_FIELDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A collection form can contain at most {MAX_FORM_FIELDS} fields.",
        )

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for field in fields:
        if not isinstance(field, dict) or set(field) - {
            "id", "label", "type", "required", "options"
        }:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The collection form contains an invalid field.",
            )
        field_id = field.get("id")
        label = field.get("label")
        field_type = field.get("type")
        required = field.get("required", False)
        options = field.get("options", [])
        if (
            not isinstance(field_id, str)
            or not FIELD_ID_PATTERN.fullmatch(field_id)
            or field_id in seen_ids
            or not isinstance(label, str)
            or not label.strip()
            or len(label.strip()) > 80
            or not isinstance(field_type, str)
            or field_type not in FIELD_TYPES
            or type(required) is not bool
            or not isinstance(options, list)
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The collection form contains an invalid field.",
            )
        if field_type == "select":
            normalized_options = [
                option.strip()
                for option in options
                if isinstance(option, str) and option.strip()
            ]
            if (
                len(normalized_options) != len(options)
                or not normalized_options
                or len(normalized_options) > MAX_OPTIONS
                or any(len(option) > 100 for option in normalized_options)
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Select fields must have between 1 and 30 valid options.",
                )
        elif options:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only select fields can define options.",
            )
        else:
            normalized_options = []

        seen_ids.add(field_id)
        validated.append(
            {
                "id": field_id,
                "label": label.strip(),
                "type": field_type,
                "required": required,
                "options": normalized_options,
            }
        )
    return validated


def validate_form_responses(
    fields: list[dict[str, Any]], values: Any
) -> dict[str, Any]:
    if not isinstance(values, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Form responses must be an object.",
        )

    allowed_ids = {field["id"] for field in fields}
    if set(values) - allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The form contains an unrecognized field.",
        )

    validated: dict[str, Any] = {}
    for field in fields:
        field_id = field["id"]
        value = values.get(field_id)
        field_type = field["type"]
        if value is None or value == "":
            if field["required"]:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} is required.",
                )
            continue

        if field_type == "checkbox":
            if type(value) is not bool or (field["required"] and not value):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be checked.",
                )
            validated[field_id] = value
            continue

        if not isinstance(value, str) or len(value) > 500:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} must be text of at most 500 characters.",
            )
        value = value.strip()
        if not value and field["required"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} is required.",
            )
        if not value:
            continue
        if field_type == "email" and not EMAIL_PATTERN.fullmatch(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} must be a valid email address.",
            )
        if field_type == "number":
            try:
                number = Decimal(value)
            except InvalidOperation as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be a number.",
                ) from exc
            if not number.is_finite():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"{field['label']} must be a finite number.",
                )
        if field_type == "select" and value not in field["options"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{field['label']} has an invalid selection.",
            )
        validated[field_id] = value

    if len(json.dumps(validated, ensure_ascii=False).encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The submitted form is too large.",
        )
    return validated


async def list_site_collections(
    db: AsyncSession, site: Site
) -> list[SiteCollection]:
    result = await db.execute(
        select(SiteCollection)
        .where(SiteCollection.site_id == site.id)
        .order_by(desc(SiteCollection.created_at))
    )
    return list(result.scalars().all())


async def get_owned_collection(
    db: AsyncSession, site: Site, collection_id: UUID
) -> SiteCollection:
    result = await db.execute(
        select(SiteCollection).where(
            SiteCollection.id == collection_id,
            SiteCollection.site_id == site.id,
        )
    )
    collection = result.scalars().first()
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return collection


async def create_collection(
    db: AsyncSession,
    site: Site,
    *,
    name: str,
    slug: str,
    description: str | None,
    amount_ngn: int,
    form_fields: Any,
    fee_bearer: str = "customer",
    historical_teller_enabled: bool = False,
) -> SiteCollection:
    normalized_name = name.strip()
    if not normalized_name or len(normalized_name) > 80:
        raise HTTPException(
            status_code=422,
            detail="Collection names must be between 1 and 80 characters.",
        )
    if amount_ngn < 1:
        raise HTTPException(status_code=422, detail="The amount must be at least ₦1.")
    normalized_description = description.strip() if description else None
    collection = SiteCollection(
        site_id=site.id,
        name=normalized_name,
        slug=normalize_collection_slug(slug),
        description=normalized_description or None,
        amount_ngn=amount_ngn,
        fee_bearer=fee_bearer,
        historical_teller_enabled=historical_teller_enabled,
        form_fields=validate_form_fields(form_fields),
    )
    db.add(collection)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A collection with that URL already exists for this site.",
        ) from exc
    await db.refresh(collection)
    return collection


async def update_collection(
    db: AsyncSession,
    site: Site,
    collection: SiteCollection,
    *,
    name: str | None = None,
    slug: str | None = None,
    description: str | None = None,
    amount_ngn: int | None = None,
    form_fields: Any | None = None,
    fee_bearer: str | None = None,
    historical_teller_enabled: bool | None = None,
) -> SiteCollection:
    if name is not None:
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > 80:
            raise HTTPException(status_code=422, detail="Collection names must be between 1 and 80 characters.")
        collection.name = normalized_name
    if slug is not None:
        collection.slug = normalize_collection_slug(slug)
    if description is not None:
        collection.description = description.strip() or None
    if amount_ngn is not None:
        if amount_ngn < 1:
            raise HTTPException(status_code=422, detail="The amount must be at least ₦1.")
        collection.amount_ngn = amount_ngn
    if form_fields is not None:
        collection.form_fields = validate_form_fields(form_fields)
    if fee_bearer is not None:
        if fee_bearer not in {"customer", "merchant"}:
            raise HTTPException(status_code=422, detail="Fee bearer must be customer or merchant.")
        collection.fee_bearer = fee_bearer
    if historical_teller_enabled is not None:
        collection.historical_teller_enabled = historical_teller_enabled
    collection.updated_at = utc_now()
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A collection with that URL already exists for this site.") from exc
    await db.refresh(collection)
    return collection


async def set_collection_published(
    db: AsyncSession, site: Site, collection: SiteCollection, published: bool
) -> SiteCollection:
    if published and (
        site.fossapay_setup_status != "ready" or not site.fossapay_split_code
    ):
        raise HTTPException(
            status_code=409,
            detail="Set up the site's FossaPay wallet before publishing collections.",
        )
    now = utc_now()
    collection.status = "published" if published else "draft"
    collection.published_at = now if published else None
    collection.updated_at = now
    await db.commit()
    await db.refresh(collection)
    return collection


async def get_public_collection(
    db: AsyncSession, site_slug: str, collection_slug: str
) -> tuple[Site, SiteCollection]:
    result = await db.execute(
        select(Site, SiteCollection)
        .join(SiteCollection, SiteCollection.site_id == Site.id)
        .where(
            Site.slug == site_slug,
            SiteCollection.slug == collection_slug,
            SiteCollection.status == "published",
            Site.fossapay_setup_status == "ready",
        )
    )
    match = result.first()
    if match is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return match[0], match[1]


async def list_collection_submissions(
    db: AsyncSession, collection: SiteCollection
) -> list[tuple[SiteCollectionSubmission, PaymentIntent | None]]:
    result = await db.execute(
        select(SiteCollectionSubmission, PaymentIntent)
        .outerjoin(
            PaymentIntent,
            PaymentIntent.id == SiteCollectionSubmission.payment_intent_id,
        )
        .where(SiteCollectionSubmission.collection_id == collection.id)
        .order_by(desc(SiteCollectionSubmission.created_at))
    )
    return [(row[0], row[1]) for row in result.all()]


