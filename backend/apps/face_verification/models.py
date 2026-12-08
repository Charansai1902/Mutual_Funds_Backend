"""Face comparison verification result models."""

import uuid

from django.db import models

from apps.documents.models import KYCDocument
from apps.kyc.models import KYCApplication


class FaceComparison(models.Model):
    """Stores facial similarity comparison outcomes for a KYC application."""

    class ComparisonType(models.TextChoices):
        PAN_VS_AADHAAR = "PAN_VS_AADHAAR", "PAN vs Aadhaar"
        PAN_VS_LIVE = "PAN_VS_LIVE", "PAN vs Live"
        AADHAAR_VS_LIVE = "AADHAAR_VS_LIVE", "Aadhaar vs Live"

    class ComparisonStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        MATCH = "MATCH", "Match"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review"
        MISMATCH = "MISMATCH", "Mismatch"
        FAILED = "FAILED", "Failed"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    class LivenessStatus(models.TextChoices):
        NOT_APPLICABLE = "NOT_APPLICABLE", "Not Applicable"
        NOT_CONFIGURED = "NOT_CONFIGURED", "Not Configured"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review"
        PASSED = "PASSED", "Passed"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kyc_application = models.ForeignKey(
        KYCApplication,
        on_delete=models.CASCADE,
        related_name="face_comparisons",
        null=True,
        blank=True,
    )
    comparison_type = models.CharField(
        max_length=24,
        choices=ComparisonType.choices,
        db_index=True,
    )
    source_document = models.ForeignKey(
        KYCDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_face_comparisons",
    )
    target_document = models.ForeignKey(
        KYCDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="target_face_comparisons",
    )
    similarity_score = models.FloatField(null=True, blank=True)
    comparison_status = models.CharField(
        max_length=24,
        choices=ComparisonStatus.choices,
        default=ComparisonStatus.PENDING,
        db_index=True,
    )
    liveness_status = models.CharField(
        max_length=24,
        choices=LivenessStatus.choices,
        default=LivenessStatus.NOT_APPLICABLE,
    )
    provider_name = models.CharField(max_length=64, default="opencv")
    quality_report = models.JSONField(default=dict, blank=True)
    error_details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["kyc_application", "comparison_type"]),
            models.Index(fields=["comparison_status"]),
        ]

    def __str__(self) -> str:
        app_ref = self.kyc_application.application_reference if self.kyc_application_id else "STANDALONE"
        return f"{app_ref} - {self.comparison_type}: {self.comparison_status}"
