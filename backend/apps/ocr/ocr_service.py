"""Modular OCR provider interface, Tesseract adapter, and PAN/Aadhaar field parsers."""

import os
import re
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pytesseract
from django.conf import settings
from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.documents.document_service import load_document_cv2_image
from apps.documents.models import KYCDocument
from core.security import mask_aadhaar, mask_pan

from .models import OCRResult


OFFICIAL_VERIFICATION_DISCLAIMER = (
    "OCR extraction is informational only and does not verify official PAN/Aadhaar authenticity "
    "with NSDL, Protean, UIDAI, or KRA systems."
)

PAN_HEADER_STOPWORDS = {
    "INCOME TAX DEPARTMENT",
    "GOVT OF INDIA",
    "GOVT. OF INDIA",
    "GOVERNMENT OF INDIA",
    "PERMANENT ACCOUNT NUMBER",
    "PERMANENT ACCOUNT NUMBER CARD",
    "SIGNATURE",
    "NAME",
    "FATHERS NAME",
    "FATHER'S NAME",
    "DATE OF BIRTH",
    "DOB",
}

AADHAAR_STOPWORDS = {
    "GOVERNMENT OF INDIA",
    "GOVT OF INDIA",
    "UNIQUE IDENTIFICATION AUTHORITY OF INDIA",
    "UIDAI",
    "AADHAAR",
    "MERA AADHAAR",
    "MERI PEHCHAN",
    "DOB",
    "YEAR OF BIRTH",
    "YOB",
    "MALE",
    "FEMALE",
    "TRANSGENDER",
    "ADDRESS",
    "VID",
}


@dataclass
class OCRProviderOutput:
    raw_text: str
    provider_name: str


class OCRProvider(ABC):
    """Abstract OCR provider interface for local or external document OCR backends."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the OCR backend is configured and ready."""

    @abstractmethod
    def extract_text(self, image_bgr: np.ndarray) -> OCRProviderOutput:
        """Extract raw text from an OpenCV BGR image."""


class TesseractOCRProvider(OCRProvider):
    """Local Tesseract OCR provider using pytesseract."""

    name = "tesseract"

    def __init__(self, cmd_path: str | None = None):
        self.cmd_path = cmd_path or getattr(settings, "KYC_TESSERACT_CMD", "") or shutil.which("tesseract") or ""

    def is_available(self) -> bool:
        return bool(self.cmd_path and os.path.exists(self.cmd_path))

    @staticmethod
    def _preprocess(image_bgr: np.ndarray) -> Image.Image:
        height, width = image_bgr.shape[:2]
        if width < 1000:
            scale = 1000.0 / max(width, 1)
            image_bgr = cv2.resize(
                image_bgr,
                (int(width * scale), int(height * scale)),
                interpolation=cv2.INTER_CUBIC,
            )
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        return Image.fromarray(enhanced)

    def extract_text(self, image_bgr: np.ndarray) -> OCRProviderOutput:
        if not self.is_available():
            raise RuntimeError("Tesseract OCR binary is not available on this host.")
        pytesseract.pytesseract.tesseract_cmd = self.cmd_path
        pil_img = self._preprocess(image_bgr)
        text = pytesseract.image_to_string(pil_img, config="--oem 3 --psm 6")
        if not text.strip():
            # Fallback segmentation mode for sparse cards
            text = pytesseract.image_to_string(pil_img, config="--oem 3 --psm 11")
        return OCRProviderOutput(raw_text=text, provider_name=self.name)


class UnavailableOCRProvider(OCRProvider):
    """Explicit unavailable provider when no supported OCR engine is configured."""

    def __init__(self, provider_name: str):
        self.name = provider_name

    def is_available(self) -> bool:
        return False

    def extract_text(self, image_bgr: np.ndarray) -> OCRProviderOutput:
        raise RuntimeError(f"OCR provider '{self.name}' is unavailable or not configured.")


def get_ocr_provider() -> OCRProvider:
    """Resolve the configured OCR provider from Django settings."""
    configured = (getattr(settings, "KYC_OCR_PROVIDER", "tesseract") or "tesseract").lower()
    if configured == "tesseract":
        return TesseractOCRProvider()
    return UnavailableOCRProvider(configured)


def _clean_lines(raw_text: str) -> list[str]:
    lines = []
    for raw_line in raw_text.splitlines():
        cleaned = re.sub(r"[^A-Za-z0-9\s./:'-]", " ", raw_line)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) >= 2:
            lines.append(cleaned)
    return lines


def _extract_dob(text: str) -> str:
    match = re.search(r"\b(\d{2}[/-]\d{2}[/-]\d{4})\b", text)
    return match.group(1) if match else ""


def _is_alpha_name_candidate(line: str, stopwords: set[str]) -> bool:
    upper = line.upper().strip(" :")
    if any(sw in upper for sw in stopwords):
        return False
    if re.search(r"\d", upper):
        return False
    alpha_only = re.sub(r"[^A-Z\s]", "", upper).strip()
    return len(alpha_only) >= 3 and len(alpha_only.split()) >= 1


def parse_pan_text(raw_text: str) -> dict[str, Any]:
    """Extract permitted, masked fields from PAN card OCR text."""
    lines = _clean_lines(raw_text)
    pan_match = re.search(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b", raw_text.upper())
    masked_pan_val = mask_pan(pan_match.group(1)) if pan_match else ""
    dob = _extract_dob(raw_text)

    display_name = ""
    father_name = ""

    # Pass 1: explicit labels
    for idx, line in enumerate(lines):
        upper = line.upper()
        father_label = re.search(r"(?:^|\b)FATHER(?:'S)?\s*NAME\s*[:\-]\s*(.+)$", upper)
        if father_label and not father_name:
            candidate = father_label.group(1).strip()
            if _is_alpha_name_candidate(candidate, PAN_HEADER_STOPWORDS):
                father_name = candidate.title()
                continue

        name_label = re.search(r"(?:^|\b)(?:NAME|HOLDER\s*NAME)\s*[:\-]\s*(.+)$", upper)
        if name_label and not display_name:
            candidate = name_label.group(1).strip()
            if _is_alpha_name_candidate(candidate, PAN_HEADER_STOPWORDS):
                display_name = candidate.title()
                continue

        if upper in {"NAME", "NAME:"} and idx + 1 < len(lines) and not display_name:
            if _is_alpha_name_candidate(lines[idx + 1], PAN_HEADER_STOPWORDS):
                display_name = lines[idx + 1].title()

        if "FATHER" in upper and idx + 1 < len(lines) and not father_name:
            if _is_alpha_name_candidate(lines[idx + 1], PAN_HEADER_STOPWORDS):
                father_name = lines[idx + 1].title()

    # Pass 2: positional fallback for label-less synthetic/real PAN text
    if not display_name:
        candidates = [line for line in lines if _is_alpha_name_candidate(line, PAN_HEADER_STOPWORDS)]
        if candidates:
            display_name = candidates[0].title()
        if not father_name and len(candidates) > 1:
            father_name = candidates[1].title()

    return {
        "display_name": display_name,
        "father_name": father_name,
        "date_of_birth": dob,
        "masked_pan": masked_pan_val,
        "document_format_detected": bool(pan_match or ("INCOME TAX" in raw_text.upper() and display_name)),
    }


def parse_aadhaar_text(raw_text: str) -> dict[str, Any]:
    """Extract permitted, masked fields from Aadhaar card OCR text (never retains full UID)."""
    lines = _clean_lines(raw_text)
    aadhaar_match = re.search(r"\b(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b", raw_text)
    masked_uid = mask_aadhaar(aadhaar_match.group(1)) if aadhaar_match else ""

    dob = _extract_dob(raw_text)
    yob_match = re.search(r"\b(?:YOB|YEAR\s*OF\s*BIRTH)\s*[:\-]?\s*(\d{4})\b", raw_text.upper())
    year_of_birth = yob_match.group(1) if yob_match else (dob[-4:] if dob else "")

    gender = ""
    upper_all = raw_text.upper()
    if re.search(r"\bFEMALE\b", upper_all):
        gender = "FEMALE"
    elif re.search(r"\bMALE\b", upper_all):
        gender = "MALE"
    elif re.search(r"\bTRANSGENDER\b", upper_all):
        gender = "TRANSGENDER"

    display_name = ""
    for line in lines:
        name_label = re.search(r"(?:^|\b)NAME\s*[:\-]\s*(.+)$", line.upper())
        if name_label:
            candidate = name_label.group(1).strip()
            if _is_alpha_name_candidate(candidate, AADHAAR_STOPWORDS):
                display_name = candidate.title()
                break

    if not display_name:
        for line in lines:
            if _is_alpha_name_candidate(line, AADHAAR_STOPWORDS):
                display_name = line.title()
                break

    return {
        "display_name": display_name,
        "date_of_birth": dob,
        "year_of_birth": year_of_birth,
        "gender": gender,
        "masked_aadhaar": masked_uid,
        "document_format_detected": bool(aadhaar_match or "AADHAAR" in upper_all or "GOVERNMENT OF INDIA" in upper_all),
    }


def run_document_ocr(
    document: KYCDocument,
    expected_type: str,
    provider: OCRProvider | None = None,
) -> dict[str, Any]:
    """Run OCR extraction on an encrypted KYCDocument and persist masked permitted fields."""
    if document.document_type != expected_type:
        raise ValidationError(
            {"document_id": f"Expected a {expected_type} document, got {document.document_type}."}
        )
    if document.is_deleted:
        raise ValidationError({"document_id": "Cannot run OCR on a deleted/purged document."})

    active_provider = provider or get_ocr_provider()
    if not active_provider.is_available():
        document.ocr_status = KYCDocument.OCRStatus.UNAVAILABLE
        document.save(update_fields=["ocr_status", "updated_at"])
        error_msg = f"OCR provider '{active_provider.name}' is not installed or unavailable."
        OCRResult.objects.create(
            document=document,
            provider_name=active_provider.name,
            status=OCRResult.Status.UNAVAILABLE,
            error_details=error_msg,
        )
        return {
            "document_id": str(document.id),
            "document_type": document.document_type,
            "ocr_status": KYCDocument.OCRStatus.UNAVAILABLE,
            "provider": active_provider.name,
            "extracted_fields": {},
            "error": error_msg,
            "disclaimer": OFFICIAL_VERIFICATION_DISCLAIMER,
        }

    try:
        image_bgr = load_document_cv2_image(document)
        ocr_output = active_provider.extract_text(image_bgr)
        parsed = (
            parse_pan_text(ocr_output.raw_text)
            if expected_type == KYCDocument.DocumentType.PAN
            else parse_aadhaar_text(ocr_output.raw_text)
        )
    except Exception as exc:
        document.ocr_status = KYCDocument.OCRStatus.FAILED
        document.save(update_fields=["ocr_status", "updated_at"])
        OCRResult.objects.create(
            document=document,
            provider_name=active_provider.name,
            status=OCRResult.Status.FAILED,
            error_details=str(exc),
        )
        return {
            "document_id": str(document.id),
            "document_type": document.document_type,
            "ocr_status": KYCDocument.OCRStatus.FAILED,
            "provider": active_provider.name,
            "extracted_fields": {},
            "error": f"OCR processing failed: {exc}",
            "disclaimer": OFFICIAL_VERIFICATION_DISCLAIMER,
        }

    has_meaningful_data = bool(
        parsed.get("display_name")
        or parsed.get("masked_pan")
        or parsed.get("masked_aadhaar")
    )
    if not has_meaningful_data:
        document.ocr_status = KYCDocument.OCRStatus.FAILED
        document.save(update_fields=["ocr_status", "updated_at"])
        error_msg = "No readable KYC text fields could be extracted from the uploaded image."
        OCRResult.objects.create(
            document=document,
            provider_name=active_provider.name,
            status=OCRResult.Status.FAILED,
            masked_summary=parsed,
            error_details=error_msg,
        )
        return {
            "document_id": str(document.id),
            "document_type": document.document_type,
            "ocr_status": KYCDocument.OCRStatus.FAILED,
            "provider": active_provider.name,
            "extracted_fields": parsed,
            "error": error_msg,
            "disclaimer": OFFICIAL_VERIFICATION_DISCLAIMER,
        }

    masked_id = parsed.get("masked_pan") or parsed.get("masked_aadhaar") or ""
    document.extracted_fields = parsed
    document.masked_identifier = masked_id
    document.ocr_status = KYCDocument.OCRStatus.COMPLETED
    document.verification_status = KYCDocument.VerificationStatus.VALIDATED
    document.save(
        update_fields=[
            "extracted_fields_encrypted",
            "masked_identifier",
            "ocr_status",
            "verification_status",
            "updated_at",
        ]
    )
    OCRResult.objects.create(
        document=document,
        provider_name=active_provider.name,
        status=OCRResult.Status.COMPLETED,
        masked_summary=parsed,
    )
    return {
        "document_id": str(document.id),
        "document_type": document.document_type,
        "ocr_status": KYCDocument.OCRStatus.COMPLETED,
        "provider": active_provider.name,
        "extracted_fields": parsed,
        "error": None,
        "disclaimer": OFFICIAL_VERIFICATION_DISCLAIMER,
    }
