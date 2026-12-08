"""Document validation, encrypted storage, quality assessment, and retention service."""

import hashlib
import io
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.services import has_active_kyc_consent
from apps.applicants.models import Applicant

from .models import KYCDocument


FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


@dataclass
class ValidatedImageResult:
    raw_bytes: bytes
    mime_type: str
    file_size: int
    sha256_checksum: str
    quality_metadata: dict[str, Any]


def require_kyc_consent(user) -> None:
    """Enforce explicit user consent before processing sensitive KYC data."""
    if not has_active_kyc_consent(user):
        raise PermissionDenied(
            "Explicit KYC processing consent is required before uploading or verifying identity documents. "
            "Record consent via POST /api/v1/auth/consent/."
        )


def compute_image_quality(image_bgr: np.ndarray) -> dict[str, Any]:
    """Compute basic image quality metrics using OpenCV."""
    height, width = image_bgr.shape[:2]
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    blur_variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    min_blur = getattr(settings, "KYC_MIN_BLUR_VARIANCE", 30.0)
    return {
        "width": int(width),
        "height": int(height),
        "blur_variance": round(blur_variance, 2),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "is_blurry": blur_variance < min_blur,
        "is_too_dark": brightness < 35.0,
        "is_overexposed": brightness > 235.0,
    }


def validate_uploaded_image(uploaded_file) -> ValidatedImageResult:
    """Validate file size, image format, magic bytes, dimensions, and decode integrity."""
    if uploaded_file is None:
        raise ValidationError({"file": "A document image file is required."})

    max_size = getattr(settings, "KYC_MAX_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024)
    file_size = getattr(uploaded_file, "size", None)
    if file_size is not None and file_size > max_size:
        raise ValidationError(
            {"file": f"File exceeds maximum allowed size of {max_size // (1024 * 1024)} MB."}
        )

    raw_bytes = uploaded_file.read()
    if not raw_bytes:
        raise ValidationError({"file": "Uploaded file is empty."})
    if len(raw_bytes) > max_size:
        raise ValidationError(
            {"file": f"File exceeds maximum allowed size of {max_size // (1024 * 1024)} MB."}
        )

    # Verify with Pillow first (checks headers/magic bytes and image structure)
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            image_format = (img.format or "").upper()
            width, height = img.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError({"file": "Invalid or corrupted image file."}) from exc

    mime_type = FORMAT_TO_MIME.get(image_format)
    allowed_mimes = getattr(settings, "KYC_ALLOWED_IMAGE_MIME_TYPES", set(FORMAT_TO_MIME.values()))
    if not mime_type or mime_type not in allowed_mimes:
        raise ValidationError({"file": "Unsupported image type. Allowed types: JPEG, PNG, WEBP."})

    min_w = getattr(settings, "KYC_MIN_IMAGE_WIDTH", 200)
    min_h = getattr(settings, "KYC_MIN_IMAGE_HEIGHT", 150)
    if width < min_w or height < min_h:
        raise ValidationError(
            {"file": f"Image resolution ({width}x{height}) is below minimum {min_w}x{min_h} pixels."}
        )

    np_buf = np.frombuffer(raw_bytes, dtype=np.uint8)
    image_bgr = cv2.imdecode(np_buf, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValidationError({"file": "Unable to decode uploaded image."})

    quality_metadata = compute_image_quality(image_bgr)
    sha256_checksum = hashlib.sha256(raw_bytes).hexdigest()

    return ValidatedImageResult(
        raw_bytes=raw_bytes,
        mime_type=mime_type,
        file_size=len(raw_bytes),
        sha256_checksum=sha256_checksum,
        quality_metadata=quality_metadata,
    )


def create_encrypted_document(
    *,
    applicant: Applicant,
    document_type: str,
    uploaded_file,
) -> KYCDocument:
    """Validate an uploaded KYC image, encrypt bytes at rest, and persist KYCDocument metadata."""
    from core.security import encrypt_bytes

    if document_type not in KYCDocument.DocumentType.values:
        raise ValidationError(
            {"document_type": f"Invalid document type. Expected one of: {', '.join(KYCDocument.DocumentType.values)}."}
        )

    validated = validate_uploaded_image(uploaded_file)
    encrypted_payload = encrypt_bytes(validated.raw_bytes)

    ext = ".jpg"
    if validated.mime_type == "image/png":
        ext = ".png"
    elif validated.mime_type == "image/webp":
        ext = ".webp"

    doc = KYCDocument(
        applicant=applicant,
        document_type=document_type,
        mime_type=validated.mime_type,
        file_size=validated.file_size,
        sha256_checksum=validated.sha256_checksum,
        is_encrypted=True,
        quality_metadata=validated.quality_metadata,
    )
    doc.file.save(f"document{ext}", ContentFile(encrypted_payload), save=False)
    doc.save()
    return doc


def load_document_bytes(document: KYCDocument) -> bytes:
    """Read and decrypt document image bytes in memory."""
    from core.security import decrypt_bytes

    if document.is_deleted or not document.file:
        raise ValidationError("Document file is no longer available or has been purged.")

    with document.file.open("rb") as fh:
        stored_bytes = fh.read()

    if document.is_encrypted:
        return decrypt_bytes(stored_bytes)
    return stored_bytes


def load_document_cv2_image(document: KYCDocument) -> np.ndarray:
    """Decode a stored KYCDocument into an OpenCV BGR image array."""
    raw_bytes = load_document_bytes(document)
    np_buf = np.frombuffer(raw_bytes, dtype=np.uint8)
    image_bgr = cv2.imdecode(np_buf, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValidationError("Stored document could not be decoded as an image.")
    return image_bgr


def decode_uploaded_cv2_image(uploaded_file) -> tuple[np.ndarray, dict[str, Any]]:
    """Validate and decode a transient uploaded image (e.g., live photograph) in memory."""
    validated = validate_uploaded_image(uploaded_file)
    np_buf = np.frombuffer(validated.raw_bytes, dtype=np.uint8)
    image_bgr = cv2.imdecode(np_buf, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise ValidationError({"file": "Unable to decode image."})
    return image_bgr, validated.quality_metadata


def purge_document(document: KYCDocument) -> KYCDocument:
    """Securely remove stored file content and mark document purged."""
    if document.file:
        storage = document.file.storage
        name = document.file.name
        if name and storage.exists(name):
            storage.delete(name)
        document.file = None
    document.extracted_fields_encrypted = ""
    document.masked_identifier = ""
    document.is_deleted = True
    document.verification_status = KYCDocument.VerificationStatus.PURGED
    document.purged_at = timezone.now()
    document.save(
        update_fields=[
            "file",
            "extracted_fields_encrypted",
            "masked_identifier",
            "is_deleted",
            "verification_status",
            "purged_at",
            "updated_at",
        ]
    )
    return document


def purge_expired_documents() -> int:
    """Delete all documents whose retention period has expired."""
    expired = KYCDocument.objects.filter(
        is_deleted=False,
        retention_expires_at__isnull=False,
        retention_expires_at__lte=timezone.now(),
    )
    count = 0
    for doc in expired:
        purge_document(doc)
        count += 1
    return count
