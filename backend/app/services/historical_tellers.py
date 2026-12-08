from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.payment import PaymentIntent
from app.models.site import Site, utc_now
from app.models.site_collection import (
    HistoricalTellerSubmission,
    SiteCollection,
    SiteCollectionReceipt,
    SiteCollectionSubmission,
)
from app.models.user import User
from app.services import site_collections as collection_service
from app.services.cloudinary_storage import (
    CloudinaryTellerStorage,
    TellerAssetStorage,
    dhash_hamming_distance,
    validate_teller_file,
)
from app.services.receipts import issue_receipt_for_historical_teller
from app.services.site_memberships import record_site_audit
from app.services.teller_ocr import OcrEngine, SelfHostedTesseractOcrEngine
from core.config import settings

TERMINAL_RETENTION_STATUSES = frozenset({"verified", "receipt_issued", "rejected"})
PENDING_OR_APPEAL_STATUSES = frozenset(
    {"submitted", "processing", "pending_review", "resubmission_required"}
)


def _normalize_ref(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = "".join(ch for ch in value.strip().upper() if ch.isalnum() or ch in "-_")
    return cleaned or None


async def _detect_duplicates_and_conflicts(
    db: AsyncSession,
    *,
    collection: SiteCollection,
    site: Site,
    file_sha256: str,
    perceptual_hash: str | None,
    claimed_reference: str | None,
    payer_email: str | None,
    payer_reference: str | None,
    parent_submission_id: UUID | None = None,
) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []
    norm_ref = _normalize_ref(claimed_reference)

    # 1. Exact SHA-256 reuse check within the same site (excluding explicit appeal parent).
    prior_rows = (
        await db.execute(
            select(HistoricalTellerSubmission).where(
                HistoricalTellerSubmission.site_id == site.id
            )
        )
    ).scalars().all()
    for prior in prior_rows:
        if parent_submission_id and prior.id == parent_submission_id:
            continue
        if prior.file_sha256 == file_sha256:
            flags.append(
                {
                    "code": "duplicate_file_hash",
                    "severity": "high",
                    "message": "Exact same teller file hash was already submitted.",
                    "matchedSubmissionId": str(prior.id),
                }
            )
        elif perceptual_hash and prior.perceptual_hash:
            dist = dhash_hamming_distance(perceptual_hash, prior.perceptual_hash)
            if dist is not None and dist <= 5:
                flags.append(
                    {
                        "code": "similar_image",
                        "severity": "medium",
                        "message": f"Uploaded image closely resembles an earlier submission (distance={dist}).",
                        "matchedSubmissionId": str(prior.id),
                    }
                )
        prior_ref = _normalize_ref(prior.claimed_reference)
        if norm_ref and prior_ref and norm_ref == prior_ref:
            flags.append(
                {
                    "code": "duplicate_reference",
                    "severity": "high",
                    "message": f"Transaction reference '{claimed_reference}' matches an earlier teller submission.",
                    "matchedSubmissionId": str(prior.id),
                }
            )
        if prior.status in {"verified", "receipt_issued"} and (
            (payer_email and prior.payer_email == payer_email)
            or (payer_reference and prior.payer_reference == payer_reference)
        ):
            flags.append(
                {
                    "code": "already_verified_historical",
                    "severity": "high",
                    "message": "An approved historical submission already exists for this payer on this collection.",
                    "matchedSubmissionId": str(prior.id),
                }
            )

    # 2. Prevent double receipting across online checkouts and historical backfills.
    if payer_email or payer_reference:
        online_rows = (
            await db.execute(
                select(SiteCollectionSubmission, PaymentIntent)
                .join(PaymentIntent, PaymentIntent.id == SiteCollectionSubmission.payment_intent_id)
                .where(
                    SiteCollectionSubmission.collection_id == collection.id,
                    PaymentIntent.status.in_(["funded", "claimed"]),
                )
            )
        ).all()
        for sub, intent in online_rows:
            sub_ref = None
            if isinstance(sub.response_data, dict):
                for key in ("student_id", "matric_no", "reg_no", "reference", "payer_reference"):
                    val = sub.response_data.get(key)
                    if isinstance(val, str) and val.strip():
                        sub_ref = val.strip()
                        break
            if (payer_email and sub.payer_email == payer_email) or (
                payer_reference and sub_ref and payer_reference.strip().lower() == sub_ref.lower()
            ):
                flags.append(
                    {
                        "code": "paid_online_checkout_exists",
                        "severity": "high",
                        "message": "This payer already has a confirmed online checkout for this collection.",
                        "matchedIntentId": str(intent.id),
                    }
                )
                break

    return flags


async def submit_historical_teller(
    db: AsyncSession,
    *,
    site: Site,
    collection: SiteCollection,
    file_bytes: bytes,
    filename: str | None,
    submitted_by_user: User | None,
    payer_name: str | None,
    payer_email: str | None,
    payer_phone_e164: str | None,
    payer_reference: str | None,
    claimed_amount_ngn: int | None,
    claimed_paid_at: datetime | None,
    claimed_bank_name: str | None,
    claimed_reference: str | None,
    response_data: dict[str, Any] | None = None,
    parent_submission_id: UUID | None = None,
    storage: TellerAssetStorage | None = None,
) -> HistoricalTellerSubmission:
    """Validate, privately store, screen for duplicates, and queue a historical teller."""
    if not collection.historical_teller_enabled:
        raise HTTPException(
            status_code=403,
            detail="Historical teller submission is not enabled for this collection.",
        )

    if parent_submission_id is not None:
        parent = await db.get(HistoricalTellerSubmission, parent_submission_id)
        if (
            parent is None
            or parent.collection_id != collection.id
            or parent.status not in {"rejected", "resubmission_required"}
        ):
            raise HTTPException(
                status_code=409,
                detail="Only rejected or resubmission-required tellers can be resubmitted.",
            )

    validated = validate_teller_file(file_bytes)
    clean_values = (
        collection_service.validate_form_responses(collection.form_fields, response_data)
        if response_data is not None and collection.form_fields
        else (response_data or {})
    )

    clean_email = payer_email.strip().lower() if payer_email and payer_email.strip() else None
    if not clean_email and isinstance(clean_values.get("email"), str):
        clean_email = clean_values["email"].strip().lower() or None
    if not clean_email and submitted_by_user and submitted_by_user.email:
        clean_email = submitted_by_user.email

    clean_name = payer_name.strip()[:120] if payer_name and payer_name.strip() else None
    if not clean_name:
        for key in ("full_name", "student_name", "name"):
            val = clean_values.get(key)
            if isinstance(val, str) and val.strip():
                clean_name = val.strip()[:120]
                break

    clean_ref = payer_reference.strip()[:120] if payer_reference and payer_reference.strip() else None
    if not clean_ref:
        for key in ("student_id", "matric_no", "reg_no", "reference"):
            val = clean_values.get(key)
            if isinstance(val, str) and val.strip():
                clean_ref = val.strip()[:120]
                break

    clean_claimed_ref = claimed_reference.strip()[:120] if claimed_reference and claimed_reference.strip() else None

    flags = await _detect_duplicates_and_conflicts(
        db,
        collection=collection,
        site=site,
        file_sha256=validated.file_sha256,
        perceptual_hash=validated.perceptual_hash,
        claimed_reference=clean_claimed_ref,
        payer_email=clean_email,
        payer_reference=clean_ref,
        parent_submission_id=parent_submission_id,
    )

    # Hard block automatic backfill duplication if the same payer already has a verified historical receipt.
    has_blocking_verified = any(
        f["code"] in {"already_verified_historical", "paid_online_checkout_exists"} for f in flags
    )
    if has_blocking_verified and parent_submission_id is None:
        raise HTTPException(
            status_code=409,
            detail="A paid online checkout or verified historical submission already exists for this payer on this collection.",
        )

    asset_storage = storage or CloudinaryTellerStorage()
    stored = await asset_storage.upload_private(
        data=validated.data,
        validated=validated,
        folder=f"{settings.CLOUDINARY_UPLOAD_FOLDER.rstrip('/')}/{site.id}",
    )

    submission = HistoricalTellerSubmission(
        site_id=site.id,
        collection_id=collection.id,
        submitted_by_user_id=submitted_by_user.id if submitted_by_user else None,
        parent_submission_id=parent_submission_id,
        payer_name=clean_name,
        payer_email=clean_email,
        payer_phone_e164=payer_phone_e164,
        payer_reference=clean_ref,
        claimed_amount_ngn=claimed_amount_ngn or collection.amount_ngn,
        claimed_paid_at=claimed_paid_at.replace(tzinfo=None)
        if claimed_paid_at and claimed_paid_at.tzinfo
        else claimed_paid_at,
        claimed_bank_name=claimed_bank_name.strip()[:120] if claimed_bank_name else None,
        claimed_reference=clean_claimed_ref,
        response_data=clean_values,
        status="submitted",
        cloudinary_public_id=stored.public_id,
        cloudinary_resource_type=stored.resource_type,
        cloudinary_delivery_type=stored.delivery_type,
        cloudinary_asset_id=stored.asset_id,
        original_filename=(filename or "teller")[:255],
        detected_mime_type=validated.detected_mime_type,
        file_size_bytes=validated.file_size_bytes,
        file_sha256=validated.file_sha256,
        perceptual_hash=validated.perceptual_hash,
        duplicate_flags=flags,
        ocr_status="pending",
    )
    db.add(submission)
    await db.flush()
    await record_site_audit(
        db,
        site_id=site.id,
        collection_id=collection.id,
        actor_type="user" if submitted_by_user else "public",
        actor_id=str(submitted_by_user.id) if submitted_by_user else clean_email,
        action="teller_resubmitted" if parent_submission_id else "teller_submitted",
        target_type="historical_teller_submission",
        target_id=str(submission.id),
        details={
            "mimeType": validated.detected_mime_type,
            "fileSizeBytes": validated.file_size_bytes,
            "duplicateFlagCount": len(flags),
        },
    )
    await db.commit()
    await db.refresh(submission)
    return submission


async def run_ocr_for_submission(
    db: AsyncSession,
    submission_id: UUID,
    *,
    raw_bytes: bytes | None = None,
    storage: TellerAssetStorage | None = None,
    ocr_engine: OcrEngine | None = None,
) -> HistoricalTellerSubmission | None:
    """Run asynchronous advisory OCR and move status to pending_review without auto-approving."""
    submission = await db.get(HistoricalTellerSubmission, submission_id)
    if submission is None:
        return None
    if submission.status in TERMINAL_RETENTION_STATUSES:
        return submission

    now = utc_now()
    submission.ocr_status = "processing"
    if submission.status == "submitted":
        submission.status = "processing"
    submission.updated_at = now
    db.add(submission)
    await db.commit()

    data = raw_bytes
    if data is None:
        if not submission.cloudinary_public_id or submission.asset_deleted_at is not None:
            submission.ocr_status = "failed"
            submission.ocr_error = "Evidence file unavailable for OCR."
            if submission.status in {"submitted", "processing"}:
                submission.status = "pending_review"
            submission.updated_at = utc_now()
            db.add(submission)
            await db.commit()
            return submission
        asset_storage = storage or CloudinaryTellerStorage()
        try:
            data = await asset_storage.download_private(
                public_id=submission.cloudinary_public_id,
                resource_type=submission.cloudinary_resource_type or "image",
                delivery_type=submission.cloudinary_delivery_type or "authenticated",
            )
        except Exception as exc:
            submission.ocr_status = "failed"
            submission.ocr_error = f"Could not fetch private evidence: {exc}"[:450]
            if submission.status in {"submitted", "processing"}:
                submission.status = "pending_review"
            submission.updated_at = utc_now()
            db.add(submission)
            await db.commit()
            return submission

    engine = ocr_engine or SelfHostedTesseractOcrEngine()
    ocr_result = engine.extract(data=data, mime_type=submission.detected_mime_type)

    submission.ocr_status = ocr_result.status
    submission.ocr_engine = ocr_result.engine
    submission.ocr_raw_text = ocr_result.raw_text
    submission.ocr_extracted_json = ocr_result.extracted_fields
    submission.ocr_confidence = ocr_result.confidence
    submission.ocr_error = ocr_result.error
    submission.ocr_processed_at = utc_now()

    # Check if OCR-extracted reference collides with earlier submissions in the same site.
    flags = list(submission.duplicate_flags or [])
    ocr_ref = _normalize_ref(
        (ocr_result.extracted_fields or {}).get("primary_reference")
        if ocr_result.extracted_fields
        else None
    )
    if ocr_ref:
        prior_with_ref = (
            await db.execute(
                select(HistoricalTellerSubmission).where(
                    HistoricalTellerSubmission.site_id == submission.site_id,
                    HistoricalTellerSubmission.id != submission.id,
                    or_(
                        HistoricalTellerSubmission.claimed_reference.isnot(None),
                        HistoricalTellerSubmission.ocr_extracted_json.isnot(None),
                    ),
                )
            )
        ).scalars().all()
        for other in prior_with_ref:
            other_ocr_ref = _normalize_ref(
                (other.ocr_extracted_json or {}).get("primary_reference")
                if other.ocr_extracted_json
                else None
            )
            if ocr_ref in {_normalize_ref(other.claimed_reference), other_ocr_ref}:
                if not any(f.get("matchedSubmissionId") == str(other.id) and f.get("code") == "ocr_reference_duplicate" for f in flags):
                    flags.append(
                        {
                            "code": "ocr_reference_duplicate",
                            "severity": "high",
                            "message": f"OCR reference '{ocr_ref}' matches another submission.",
                            "matchedSubmissionId": str(other.id),
                        }
                    )

    if ocr_result.confidence is not None and ocr_result.confidence < 50:
        flags.append(
            {
                "code": "low_ocr_confidence",
                "severity": "medium",
                "message": f"Low OCR confidence ({ocr_result.confidence}%); manual inspection advised.",
            }
        )
    submission.duplicate_flags = flags

    # OCR NEVER auto-approves; always route to human pending_review.
    if submission.status in {"submitted", "processing"}:
        submission.status = "pending_review"
    submission.updated_at = utc_now()
    db.add(submission)
    await record_site_audit(
        db,
        site_id=submission.site_id,
        collection_id=submission.collection_id,
        actor_type="system",
        actor_id=ocr_result.engine,
        action="teller_ocr_completed",
        target_type="historical_teller_submission",
        target_id=str(submission.id),
        details={
            "ocrStatus": ocr_result.status,
            "confidence": ocr_result.confidence,
            "duplicateFlagCount": len(flags),
        },
    )
    await db.commit()
    await db.refresh(submission)
    return submission


async def review_historical_teller(
    db: AsyncSession,
    *,
    teller: HistoricalTellerSubmission,
    reviewer: User,
    decision: str,  # approve | reject | request_resubmission
    reason: str | None = None,
    corrected_fields: dict[str, Any] | None = None,
) -> tuple[HistoricalTellerSubmission, Any | None]:
    """Apply an explicit human review transition idempotently and record audit trail."""
    now = utc_now()
    if decision not in {"approve", "reject", "request_resubmission"}:
        raise HTTPException(status_code=422, detail="Invalid review decision.")

    if decision in {"reject", "request_resubmission"} and not (reason and reason.strip()):
        raise HTTPException(
            status_code=422,
            detail="Provide a clear reason when rejecting or requesting resubmission.",
        )

    if decision == "approve":
        if teller.status == "receipt_issued":
            receipt = await issue_receipt_for_historical_teller(
                db, teller=teller, reviewer=reviewer
            )
            return teller, receipt
        if teller.status not in {"submitted", "processing", "pending_review", "verified"}:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot approve a historical teller currently in '{teller.status}' state.",
            )
        if corrected_fields:
            teller.reviewer_corrected_fields = corrected_fields
            if isinstance(corrected_fields.get("claimed_amount_ngn"), int) and corrected_fields["claimed_amount_ngn"] >= 1:
                teller.claimed_amount_ngn = corrected_fields["claimed_amount_ngn"]
            if isinstance(corrected_fields.get("claimed_reference"), str):
                teller.claimed_reference = corrected_fields["claimed_reference"].strip()[:120] or teller.claimed_reference
            if isinstance(corrected_fields.get("payer_name"), str):
                teller.payer_name = corrected_fields["payer_name"].strip()[:120] or teller.payer_name
        teller.status = "verified"
        teller.reviewed_by_user_id = reviewer.id
        teller.reviewed_at = now
        teller.review_reason = reason.strip()[:500] if reason and reason.strip() else "Verified by site reviewer"
        teller.retention_eligible_at = now + timedelta(days=settings.TELLER_RETENTION_DAYS)
        teller.updated_at = now
        db.add(teller)
        await db.flush()

        receipt = await issue_receipt_for_historical_teller(
            db, teller=teller, reviewer=reviewer
        )
        teller.status = "receipt_issued"
        teller.updated_at = utc_now()
        db.add(teller)
        await record_site_audit(
            db,
            site_id=teller.site_id,
            collection_id=teller.collection_id,
            actor_type="user",
            actor_id=str(reviewer.id),
            action="teller_approved",
            target_type="historical_teller_submission",
            target_id=str(teller.id),
            reason=teller.review_reason,
            details={
                "receiptId": str(receipt.id),
                "receiptNumber": receipt.receipt_number,
                "correctedFields": corrected_fields or {},
            },
        )
        await db.commit()
        await db.refresh(teller)
        await db.refresh(receipt)
        return teller, receipt

    if decision == "reject":
        if teller.status == "rejected":
            return teller, None
        if teller.status in {"verified", "receipt_issued"}:
            raise HTTPException(
                status_code=409,
                detail="Approved historical tellers with issued receipts cannot be rejected; revoke the receipt instead.",
            )
        teller.status = "rejected"
        teller.reviewed_by_user_id = reviewer.id
        teller.reviewed_at = now
        teller.review_reason = reason.strip()[:500] if reason else None
        teller.retention_eligible_at = now + timedelta(days=settings.TELLER_RETENTION_DAYS)
        teller.updated_at = now
        if corrected_fields:
            teller.reviewer_corrected_fields = corrected_fields
        db.add(teller)
        await record_site_audit(
            db,
            site_id=teller.site_id,
            collection_id=teller.collection_id,
            actor_type="user",
            actor_id=str(reviewer.id),
            action="teller_rejected",
            target_type="historical_teller_submission",
            target_id=str(teller.id),
            reason=teller.review_reason,
        )
        await db.commit()
        await db.refresh(teller)
        return teller, None

    # request_resubmission: keep retention_eligible_at=None so evidence remains intact for appeal.
    if teller.status == "resubmission_required":
        return teller, None
    if teller.status in {"verified", "receipt_issued"}:
        raise HTTPException(
            status_code=409,
            detail="Approved tellers cannot be moved back to resubmission required.",
        )
    teller.status = "resubmission_required"
    teller.reviewed_by_user_id = reviewer.id
    teller.reviewed_at = now
    teller.review_reason = reason.strip()[:500] if reason else None
    teller.retention_eligible_at = None
    teller.updated_at = now
    db.add(teller)
    await record_site_audit(
        db,
        site_id=teller.site_id,
        collection_id=teller.collection_id,
        actor_type="user",
        actor_id=str(reviewer.id),
        action="teller_resubmission_requested",
        target_type="historical_teller_submission",
        target_id=str(teller.id),
        reason=teller.review_reason,
    )
    await db.commit()
    await db.refresh(teller)
    return teller, None


async def run_teller_retention_cleanup(
    db: AsyncSession,
    *,
    storage: TellerAssetStorage | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Delete private Cloudinary teller files eligible after 1-day post-review retention."""
    cutoff = now or utc_now()
    candidates = (
        await db.execute(
            select(HistoricalTellerSubmission).where(
                HistoricalTellerSubmission.status.in_(list(TERMINAL_RETENTION_STATUSES)),
                HistoricalTellerSubmission.retention_eligible_at.isnot(None),
                HistoricalTellerSubmission.retention_eligible_at <= cutoff,
                HistoricalTellerSubmission.asset_deleted_at.is_(None),
                HistoricalTellerSubmission.cloudinary_public_id.isnot(None),
            )
        )
    ).scalars().all()

    asset_storage = storage or CloudinaryTellerStorage()
    deleted_count = 0
    skipped_count = 0
    failed_count = 0

    for item in candidates:
        # Never delete if a child appeal/resubmission is still pending review.
        active_child = (
            await db.execute(
                select(HistoricalTellerSubmission.id).where(
                    HistoricalTellerSubmission.parent_submission_id == item.id,
                    HistoricalTellerSubmission.status.in_(list(PENDING_OR_APPEAL_STATUSES)),
                )
            )
        ).first()
        if active_child is not None:
            skipped_count += 1
            continue

        try:
            ok = await asset_storage.delete_private(
                public_id=item.cloudinary_public_id or "",
                resource_type=item.cloudinary_resource_type or "image",
                delivery_type=item.cloudinary_delivery_type or "authenticated",
            )
        except Exception:
            ok = False

        if not ok:
            failed_count += 1
            continue

        item.asset_deleted_at = cutoff
        item.updated_at = utc_now()
        db.add(item)
        await record_site_audit(
            db,
            site_id=item.site_id,
            collection_id=item.collection_id,
            actor_type="system",
            actor_id="teller_retention_cleanup",
            action="teller_asset_deleted",
            target_type="historical_teller_submission",
            target_id=str(item.id),
            details={"publicId": item.cloudinary_public_id},
        )
        deleted_count += 1

    await db.commit()
    return {
        "checked": len(candidates),
        "deleted": deleted_count,
        "skipped": skipped_count,
        "failed": failed_count,
    }
