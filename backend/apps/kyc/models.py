"""KYC Application workflow models."""

import uuid

from django.conf import settings
from django.db import models, transaction

from apps.applicants.models import Applicant
from apps.documents.models import KYCDocument


class KYCApplication(models.Model):
    """Represents a mutual fund KYC verification application and its review lifecycle."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review Required"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    class OverallDecision(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RECOMMENDED_REVIEW = "RECOMMENDED_REVIEW", "Automated Checks Passed - Pending Officer Review"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review Required"
        REJECTED = "REJECTED", "Rejected"
        APPROVED = "APPROVED", "Approved by Officer"

    class FinalDecision(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        MANUAL_REVIEW = "MANUAL_REVIEW", "Manual Review"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    applicant = models.ForeignKey(
        Applicant,
        on_delete=models.CASCADE,
        related_name="kyc_applications",
    )
    application_reference = models.CharField(
        max_length=32,
        unique=True,
        editable=False,
        db_index=True,
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    pan_document = models.ForeignKey(
        KYCDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pan_applications",
    )
    aadhaar_document = models.ForeignKey(
        KYCDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="aadhaar_applications",
    )
    live_document = models.ForeignKey(
        KYCDocument,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="live_applications",
    )
    entered_name = models.CharField(max_length=255, blank=True)
    overall_decision = models.CharField(
        max_length=32,
        choices=OverallDecision.choices,
        default=OverallDecision.PENDING,
        db_index=True,
    )
    final_decision = models.CharField(
        max_length=24,
        choices=FinalDecision.choices,
        default=FinalDecision.PENDING,
        db_index=True,
    )
    assigned_officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_kyc_applications",
    )
    review_notes = models.TextField(blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["applicant", "status"]),
            models.Index(fields=["application_reference"]),
            models.Index(fields=["assigned_officer", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.application_reference:
            with transaction.atomic():
                next_num = KYCApplication.objects.count() + 1
                candidate = f"KYC-{next_num:06d}"
                while KYCApplication.objects.filter(application_reference=candidate).exists():
                    candidate = f"KYC-{uuid.uuid4().hex[:8].upper()}"
                self.application_reference = candidate
        if not self.entered_name and self.applicant_id:
            self.entered_name = self.applicant.full_name
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.application_reference} ({self.status})"
