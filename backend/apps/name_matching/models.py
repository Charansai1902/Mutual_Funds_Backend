"""Name comparison result models."""

import uuid

from django.db import models

from apps.kyc.models import KYCApplication


class NameComparison(models.Model):
    """Stores applicant-entered name vs PAN display name comparison results."""

    class MatchStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        MATCH = "MATCH", "Match"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review"
        MISMATCH = "MISMATCH", "Mismatch"
        FAILED = "FAILED", "Failed"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kyc_application = models.ForeignKey(
        KYCApplication,
        on_delete=models.CASCADE,
        related_name="name_comparisons",
        null=True,
        blank=True,
    )
    entered_name = models.CharField(max_length=255)
    extracted_pan_name = models.CharField(max_length=255, blank=True)
    normalized_entered_name = models.CharField(max_length=255, blank=True)
    normalized_pan_name = models.CharField(max_length=255, blank=True)
    similarity_score = models.FloatField(null=True, blank=True)
    match_status = models.CharField(
        max_length=24,
        choices=MatchStatus.choices,
        default=MatchStatus.PENDING,
        db_index=True,
    )
    match_details = models.JSONField(default=dict, blank=True)
    error_details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["kyc_application", "match_status"]),
        ]

    def __str__(self) -> str:
        app_ref = self.kyc_application.application_reference if self.kyc_application_id else "STANDALONE"
        return f"{app_ref} - Name {self.match_status}"
