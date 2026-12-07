import hashlib
import time
from dataclasses import dataclass
from io import BytesIO
from typing import Protocol
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader

from core.config import settings

# Cap image pixels to prevent decompression-bomb DoS.
Image.MAX_IMAGE_PIXELS = 25_000_000

ALLOWED_TELLER_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "application/pdf"})
MAX_PDF_PAGES = 15
_DISALLOWED_PDF_MARKERS = (b"/JavaScript", b"/JS", b"/Launch")


@dataclass(frozen=True)
class ValidatedTellerFile:
    data: bytes
    detected_mime_type: str
    file_size_bytes: int
    file_sha256: str
    perceptual_hash: str | None
    resource_type: str


@dataclass(frozen=True)
class StoredTellerAsset:
    public_id: str
    resource_type: str
    delivery_type: str
    asset_id: str | None


class TellerAssetStorage(Protocol):
    async def upload_private(
        self,
        *,
        data: bytes,
        validated: ValidatedTellerFile,
        folder: str,
    ) -> StoredTellerAsset: ...

    async def download_private(
        self,
        *,
        public_id: str,
        resource_type: str,
        delivery_type: str,
    ) -> bytes: ...

    async def delete_private(
        self,
        *,
        public_id: str,
        resource_type: str,
        delivery_type: str,
    ) -> bool: ...


def compute_dhash(image: Image.Image) -> str:
    """Compute a 64-bit difference hash for duplicate/near-duplicate teller screening."""
    grayscale = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(grayscale.getdata())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def dhash_hamming_distance(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except ValueError:
        return None


def _detect_magic_mime(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_teller_file(data: bytes) -> ValidatedTellerFile:
    """Validate uploaded bytes strictly by magic header, structure, and 2 MB cap."""
    max_bytes = settings.TELLER_MAX_UPLOAD_BYTES
    if not data:
        raise HTTPException(status_code=422, detail="Uploaded teller file is empty.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Teller uploads cannot exceed {max_bytes // (1024 * 1024)} MB.",
        )

    mime = _detect_magic_mime(data)
    if mime not in ALLOWED_TELLER_MIMES:
        raise HTTPException(
            status_code=422,
            detail="Only PNG, JPEG, WEBP images or PDF files are accepted.",
        )

    sha256 = hashlib.sha256(data).hexdigest()

    if mime == "application/pdf":
        for marker in _DISALLOWED_PDF_MARKERS:
            if marker in data:
                raise HTTPException(
                    status_code=422,
                    detail="PDFs containing active scripts or launch actions are not accepted.",
                )
        try:
            reader = PdfReader(BytesIO(data), strict=False)
            page_count = len(reader.pages)
        except Exception as exc:
            raise HTTPException(
                status_code=422, detail="The uploaded PDF file could not be read safely."
            ) from exc
        if page_count < 1 or page_count > MAX_PDF_PAGES:
            raise HTTPException(
                status_code=422,
                detail=f"PDF teller uploads must contain between 1 and {MAX_PDF_PAGES} pages.",
            )
        return ValidatedTellerFile(
            data=data,
            detected_mime_type=mime,
            file_size_bytes=len(data),
            file_sha256=sha256,
            perceptual_hash=None,
            resource_type="raw",
        )

    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
        with Image.open(BytesIO(data)) as img:
            img.load()
            if img.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Unsupported decoded format")
            dhash = compute_dhash(img)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=422, detail="The uploaded image could not be decoded safely."
        ) from exc

    return ValidatedTellerFile(
        data=data,
        detected_mime_type=mime,
        file_size_bytes=len(data),
        file_sha256=sha256,
        perceptual_hash=dhash,
        resource_type="image",
    )


def _cloudinary_signature(params: dict[str, str], api_secret: str) -> str:
    to_sign = "&".join(f"{k}={params[k]}" for k in sorted(params) if params[k] != "")
    return hashlib.sha1((to_sign + api_secret).encode("utf-8")).hexdigest()


class CloudinaryTellerStorage:
    """Private Cloudinary asset client using authenticated delivery (never public URLs)."""

    def __init__(
        self,
        *,
        cloud_name: str | None = None,
        api_key: str | None = None,
        api_secret: str | None = None,
    ) -> None:
        self.cloud_name = (cloud_name or settings.CLOUDINARY_CLOUD_NAME or "").strip()
        self.api_key = (api_key or settings.CLOUDINARY_API_KEY or "").strip()
        self.api_secret = (api_secret or settings.CLOUDINARY_API_SECRET or "").strip()

    def ensure_configured(self) -> None:
        if not (self.cloud_name and self.api_key and self.api_secret):
            raise HTTPException(
                status_code=503,
                detail="Private teller storage (Cloudinary) is not configured on the server.",
            )

    async def upload_private(
        self,
        *,
        data: bytes,
        validated: ValidatedTellerFile,
        folder: str,
    ) -> StoredTellerAsset:
        self.ensure_configured()
        timestamp = str(int(time.time()))
        signed_params = {
            "access_mode": "authenticated",
            "folder": folder,
            "timestamp": timestamp,
            "type": "authenticated",
            "unique_filename": "true",
            "use_filename": "false",
        }
        signature = _cloudinary_signature(signed_params, self.api_secret)
        ext = {
            "application/pdf": "pdf",
            "image/png": "png",
            "image/jpeg": "jpg",
            "image/webp": "webp",
        }[validated.detected_mime_type]

        url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{validated.resource_type}/upload"
        form_data = {
            **signed_params,
            "api_key": self.api_key,
            "signature": signature,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                url,
                data=form_data,
                files={"file": (f"teller.{ext}", data, validated.detected_mime_type)},
            )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail="Failed to store teller file privately in Cloudinary.",
            )
        payload = resp.json()
        public_id = payload.get("public_id")
        if not public_id:
            raise HTTPException(
                status_code=502,
                detail="Cloudinary did not return an asset identifier.",
            )
        return StoredTellerAsset(
            public_id=str(public_id),
            resource_type=str(payload.get("resource_type") or validated.resource_type),
            delivery_type=str(payload.get("type") or "authenticated"),
            asset_id=str(payload["asset_id"]) if payload.get("asset_id") else None,
        )

    def build_private_download_url(
        self,
        *,
        public_id: str,
        resource_type: str,
        delivery_type: str,
        expires_in_seconds: int = 120,
    ) -> str:
        self.ensure_configured()
        timestamp = str(int(time.time()))
        expires_at = str(int(time.time()) + expires_in_seconds)
        signed_params = {
            "attachment": "false",
            "expires_at": expires_at,
            "public_id": public_id,
            "timestamp": timestamp,
            "type": delivery_type or "authenticated",
        }
        signature = _cloudinary_signature(signed_params, self.api_secret)
        query = urlencode(
            {
                **signed_params,
                "api_key": self.api_key,
                "signature": signature,
            }
        )
        return f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{resource_type}/download?{query}"

    async def download_private(
        self,
        *,
        public_id: str,
        resource_type: str,
        delivery_type: str,
    ) -> bytes:
        url = self.build_private_download_url(
            public_id=public_id,
            resource_type=resource_type,
            delivery_type=delivery_type,
        )
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            resp = await client.get(url)
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail="Could not retrieve private teller file from Cloudinary.",
            )
        return resp.content

    async def delete_private(
        self,
        *,
        public_id: str,
        resource_type: str,
        delivery_type: str,
    ) -> bool:
        self.ensure_configured()
        timestamp = str(int(time.time()))
        signed_params = {
            "invalidate": "true",
            "public_id": public_id,
            "timestamp": timestamp,
            "type": delivery_type or "authenticated",
        }
        signature = _cloudinary_signature(signed_params, self.api_secret)
        url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/{resource_type}/destroy"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url,
                data={
                    **signed_params,
                    "api_key": self.api_key,
                    "signature": signature,
                },
            )
        if resp.status_code >= 400:
            return False
        result = resp.json().get("result")
        return result in {"ok", "not found"}
