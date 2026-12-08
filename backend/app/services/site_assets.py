"""Cloudinary-backed public assets used by the site builder."""

import io
import time
from dataclasses import dataclass

import httpx
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

from app.services.cloudinary_storage import _cloudinary_signature
from core.config import settings

MAX_LOGO_BYTES = 5 * 1024 * 1024
ALLOWED_LOGO_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/svg+xml"})


@dataclass(frozen=True)
class StoredSiteLogo:
    public_id: str
    secure_url: str
    asset_id: str | None


def _detect_logo_mime(data: bytes) -> str:
    if not data or len(data) > MAX_LOGO_BYTES:
        raise HTTPException(status_code=413, detail="Logos must be smaller than 5 MB.")
    if data.lstrip().startswith(b"<svg") or b"<svg" in data[:512]:
        return "image/svg+xml"
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            mime = Image.MIME.get(image.format)
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=422, detail="Upload a valid PNG, JPEG, WebP, or SVG logo.") from exc
    if mime not in ALLOWED_LOGO_MIMES:
        raise HTTPException(status_code=422, detail="Upload a valid PNG, JPEG, WebP, or SVG logo.")
    return mime


def is_cloudinary_logo_configured() -> bool:
    return bool(
        (settings.CLOUDINARY_CLOUD_NAME or "").strip()
        and (settings.CLOUDINARY_API_KEY or "").strip()
        and (settings.CLOUDINARY_API_SECRET or "").strip()
    )


class CloudinarySiteAssetStorage:
    """Upload public brand assets; site logos are intended for public page rendering."""

    async def upload_logo(self, *, data: bytes, filename: str | None, site_id: str) -> StoredSiteLogo:
        del filename
        cloud_name = (settings.CLOUDINARY_CLOUD_NAME or "").strip()
        api_key = (settings.CLOUDINARY_API_KEY or "").strip()
        api_secret = (settings.CLOUDINARY_API_SECRET or "").strip()
        if not is_cloudinary_logo_configured():
            raise HTTPException(status_code=503, detail="Site logo storage (Cloudinary) is not configured.")
        mime = _detect_logo_mime(data)
        timestamp = str(int(time.time()))
        folder = "veil/site-logos"
        params = {"folder": folder, "timestamp": timestamp, "unique_filename": "true", "use_filename": "false"}
        signature = _cloudinary_signature(params, api_secret)
        extension = "svg" if mime == "image/svg+xml" else mime.split("/")[1].replace("jpeg", "jpg")
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload",
                data={**params, "api_key": api_key, "signature": signature, "context": f"site_id={site_id}"},
                files={"file": (f"logo.{extension}", data, mime)},
            )
        if response.status_code >= 400:
            raise HTTPException(status_code=502, detail="Cloudinary could not store the site logo.")
        payload = response.json()
        secure_url = payload.get("secure_url")
        public_id = payload.get("public_id")
        if not secure_url or not public_id:
            raise HTTPException(status_code=502, detail="Cloudinary did not return the site logo URL.")
        return StoredSiteLogo(public_id=public_id, secure_url=secure_url, asset_id=payload.get("asset_id"))
