import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Protocol

from PIL import Image, ImageOps
from pypdf import PdfReader
import pytesseract

from core.config import settings

# Evaluates fin-eng-basics/receipt_field_extraction.ipynb line grouping & contrast ideas,
# replacing retail-receipt heuristics (qty/rebate/item table) with bank teller patterns.
NGN_AMOUNT_PATTERN = re.compile(
    r"(?:₦|NGN|N)\s*([0-9][0-9,]*(?:\.\d{1,2})?)|"
    r"\b(?:amount|amt|total|paid|sum)\b[^0-9\n]{0,12}([0-9][0-9,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
DATE_PATTERN = re.compile(
    r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b"
)
REFERENCE_PATTERN = re.compile(
    r"\b(?:ref(?:erence)?|session\s*id|trn|trx|teller\s*(?:no|id|#)?|nibss)\s*[:#-]?\s*([A-Z0-9-]{6,40})\b",
    re.IGNORECASE,
)
BANK_KEYWORDS = (
    "access bank",
    "gtbank",
    "guaranty trust",
    "zenith",
    "uba",
    "united bank for africa",
    "first bank",
    "fidelity",
    "union bank",
    "ecobank",
    "fcmb",
    "stanbic",
    "sterling",
    "polaris",
    "wema",
    "kuda",
    "opay",
    "palmpay",
    "moniepoint",
    "providus",
)


@dataclass(frozen=True)
class OcrResult:
    status: str  # completed | unavailable | failed
    engine: str | None
    raw_text: str | None
    extracted_fields: dict[str, Any] | None
    confidence: float | None
    error: str | None = None


class OcrEngine(Protocol):
    def extract(self, *, data: bytes, mime_type: str) -> OcrResult: ...


def extract_teller_candidate_fields(raw_text: str) -> dict[str, Any]:
    """Extract advisory candidate teller fields; never treated as verification."""
    amounts: list[str] = []
    for m in NGN_AMOUNT_PATTERN.finditer(raw_text):
        candidate = (m.group(1) or m.group(2) or "").replace(",", "").strip()
        if candidate and candidate not in amounts:
            amounts.append(candidate)

    dates = []
    for m in DATE_PATTERN.finditer(raw_text):
        val = m.group(1).strip()
        if val not in dates:
            dates.append(val)

    references = []
    for m in REFERENCE_PATTERN.finditer(raw_text):
        val = m.group(1).strip()
        if val not in references:
            references.append(val)

    lower = raw_text.lower()
    banks = [b.title() for b in BANK_KEYWORDS if b in lower]

    return {
        "amounts": amounts[:5],
        "primary_amount": amounts[0] if amounts else None,
        "dates": dates[:5],
        "primary_date": dates[0] if dates else None,
        "references": references[:5],
        "primary_reference": references[0] if references else None,
        "banks": banks[:5],
        "primary_bank": banks[0] if banks else None,
    }


def _preprocess_for_tesseract(img: Image.Image) -> Image.Image:
    """Lightweight contrast normalization inspired by fin-eng-basics contrast-gap tuning."""
    gray = ImageOps.grayscale(img)
    return ImageOps.autocontrast(gray, cutoff=2)


def _run_tesseract_on_image(img: Image.Image, tesseract_cmd: str) -> tuple[str, float | None]:
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    prepared = _preprocess_for_tesseract(img)
    data = pytesseract.image_to_data(prepared, output_type=pytesseract.Output.DICT)
    lines: dict[tuple[int, int, int], list[tuple[int, str]]] = {}
    confs: list[int] = []
    texts = data.get("text", [])
    for idx, word in enumerate(texts):
        cleaned = (word or "").strip()
        try:
            conf = int(float(data["conf"][idx]))
        except (ValueError, TypeError, KeyError):
            conf = -1
        if cleaned and conf >= 0:
            key = (
                int(data["block_num"][idx]),
                int(data["par_num"][idx]),
                int(data["line_num"][idx]),
            )
            lines.setdefault(key, []).append((int(data["left"][idx]), cleaned))
            confs.append(conf)
    ordered = [
        " ".join(token for _, token in sorted(lines[k], key=lambda item: item[0]))
        for k in sorted(lines)
    ]
    raw_text = "\n".join(ordered).strip() or pytesseract.image_to_string(prepared).strip()
    avg_conf = round(sum(confs) / len(confs), 2) if confs else None
    return raw_text, avg_conf


class SelfHostedTesseractOcrEngine:
    """Self-hosted Tesseract + PDF text extraction; never sends documents to 3rd-party APIs."""

    def extract(self, *, data: bytes, mime_type: str) -> OcrResult:
        if not settings.TELLER_OCR_ENABLED:
            return OcrResult(
                status="unavailable",
                engine="disabled",
                raw_text=None,
                extracted_fields=None,
                confidence=None,
                error="OCR processing is disabled by configuration; human review required.",
            )

        tesseract_cmd = (settings.TELLER_TESSERACT_CMD or "").strip() or shutil.which("tesseract")

        if mime_type == "application/pdf":
            return self._extract_pdf(data=data, tesseract_cmd=tesseract_cmd)

        if not tesseract_cmd:
            return OcrResult(
                status="unavailable",
                engine="tesseract",
                raw_text=None,
                extracted_fields=None,
                confidence=None,
                error="Self-hosted Tesseract binary is not installed; routed straight to human review.",
            )

        try:
            with Image.open(BytesIO(data)) as img:
                raw_text, conf = _run_tesseract_on_image(img, tesseract_cmd)
        except Exception as exc:
            return OcrResult(
                status="failed",
                engine="tesseract",
                raw_text=None,
                extracted_fields=None,
                confidence=None,
                error=str(exc)[:450],
            )

        return OcrResult(
            status="completed",
            engine="tesseract",
            raw_text=raw_text,
            extracted_fields=extract_teller_candidate_fields(raw_text),
            confidence=conf,
        )

    def _extract_pdf(self, *, data: bytes, tesseract_cmd: str | None) -> OcrResult:
        try:
            reader = PdfReader(BytesIO(data), strict=False)
            embedded = "\n".join((page.extract_text() or "").strip() for page in reader.pages[:5]).strip()
        except Exception:
            embedded = ""

        if embedded:
            return OcrResult(
                status="completed",
                engine="pypdf_text",
                raw_text=embedded,
                extracted_fields=extract_teller_candidate_fields(embedded),
                confidence=None,
            )

        pdftoppm = shutil.which("pdftoppm")
        if not pdftoppm or not tesseract_cmd:
            return OcrResult(
                status="unavailable",
                engine="tesseract",
                raw_text=None,
                extracted_fields=None,
                confidence=None,
                error="PDF has no embedded text and Tesseract/pdftoppm is unavailable; routed to human review.",
            )

        # Short-lived ephemeral processing directory; always deleted cleanly on exit.
        try:
            with tempfile.TemporaryDirectory(prefix="veil_ocr_") as tmpdir:
                pdf_path = Path(tmpdir) / "teller.pdf"
                pdf_path.write_bytes(data)
                prefix = Path(tmpdir) / "page"
                subprocess.run(
                    [pdftoppm, "-png", "-f", "1", "-l", "3", "-r", "180", str(pdf_path), str(prefix)],
                    check=True,
                    capture_output=True,
                    timeout=20,
                )
                page_texts: list[str] = []
                confs: list[float] = []
                for img_path in sorted(Path(tmpdir).glob("page-*.png")):
                    with Image.open(img_path) as img:
                        text, conf = _run_tesseract_on_image(img, tesseract_cmd)
                    if text:
                        page_texts.append(text)
                    if conf is not None:
                        confs.append(conf)
            combined = "\n\n".join(page_texts).strip()
            avg_conf = round(sum(confs) / len(confs), 2) if confs else None
            return OcrResult(
                status="completed",
                engine="tesseract_pdf",
                raw_text=combined,
                extracted_fields=extract_teller_candidate_fields(combined),
                confidence=avg_conf,
            )
        except Exception as exc:
            return OcrResult(
                status="failed",
                engine="tesseract_pdf",
                raw_text=None,
                extracted_fields=None,
                confidence=None,
                error=str(exc)[:450],
            )
