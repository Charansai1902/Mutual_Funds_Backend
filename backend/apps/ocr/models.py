"""OCR extraction execution record models."""

import uuid

from django.db import models

from apps.documents.models import KYCDocument


class OCRResult(models.Model):
    """Tracks OCR extraction attempts and masked field summaries per document."""

    class Status(models.TextChoices):
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(
        KYCDocument,
        on_delete=models.CASCADE,
        related_name="ocr_results",
    )
    provider_name = models.CharField(max_length=64)
    status = models.CharField(max_length=20, choices=Status.choices, db_index=True)
    masked_summary = models.JSONField(default=dict, blank=True)
    error_details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["document", "status"]),
        ]

    def __str__(self) -> str:
        return f"OCR {self.document_id} - {self.status}"
