"""KYC Document models supporting encrypted storage, masked IDs, and retention."""

import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.applicants.models import Applicant
from core.security import decrypt_json, encrypt_json


def kyc_document_upload_path(instance, filename: str) -> str:
    """Store uploads under an applicant-scoped UUID path without exposing original filenames."""
    ext = os.path.splitext(filename)[1].lower() or ".bin"
    return f"kyc_documents/{instance.applicant.application_reference}/{uuid.uuid4().hex}{ext}.enc"


class KYCDocument(models.Model):
    """Stores metadata and encrypted reference for PAN, Aadhaar, and live selfie artifacts."""

    class DocumentType(models.TextChoices):
        PAN = "PAN", "PAN Card"
        AADHAAR = "AADHAAR", "Aadhaar Card"
        LIVE_PHOTO = "LIVE_PHOTO", "Live Applicant Photograph"

    class OCRStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"
        NOT_APPLICABLE = "NOT_APPLICABLE", "Not Applicable"

    class VerificationStatus(models.TextChoices):
        UPLOADED = "UPLOADED", "Uploaded"
        VALIDATED = "VALIDATED", "Validated"
        REJECTED = "REJECTED", "Rejected"
        PURGED = "PURGED", "Purged"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    applicant = models.ForeignKey(
        Applicant,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    document_type = models.CharField(
        max_length=20,
        choices=DocumentType.choices,
        db_index=True,
    )
    file = models.FileField(upload_to=kyc_document_upload_path, null=True, blank=True)
    mime_type = models.CharField(max_length=64, blank=True)
    file_size = models.PositiveIntegerField(default=0)
    sha256_checksum = models.CharField(max_length=64, blank=True, db_index=True)
    is_encrypted = models.BooleanField(default=True)
    ocr_status = models.CharField(
        max_length=20,
        choices=OCRStatus.choices,
        default=OCRStatus.PENDING,
        db_index=True,
    )
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UPLOADED,
        db_index=True,
    )
    masked_identifier = models.CharField(max_length=32, blank=True)
    extracted_fields_encrypted = models.TextField(blank=True)
    quality_metadata = models.JSONField(default=dict, blank=True)
    retention_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    purged_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [
            models.Index(fields=["applicant", "document_type", "is_deleted"]),
            models.Index(fields=["retention_expires_at", "is_deleted"]),
        ]

    def save(self, *args, **kwargs):
        if not self.retention_expires_at:
            days = getattr(settings, "KYC_DOCUMENT_RETENTION_DAYS", 90)
            self.retention_expires_at = timezone.now() + timedelta(days=days)
        if self.document_type == self.DocumentType.LIVE_PHOTO and self.ocr_status == self.OCRStatus.PENDING:
            self.ocr_status = self.OCRStatus.NOT_APPLICABLE
        super().save(*args, **kwargs)

    @property
    def extracted_fields(self) -> dict:
        return decrypt_json(self.extracted_fields_encrypted)

    @extracted_fields.setter
    def extracted_fields(self, value: dict):
        self.extracted_fields_encrypted = encrypt_json(value or {})

    def __str__(self) -> str:
        return f"{self.applicant.application_reference} - {self.document_type} ({self.id})"
