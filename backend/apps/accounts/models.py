"""User and consent models for authentication and compliance tracking."""

import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model with explicit KYC role support."""

    class Role(models.TextChoices):
        APPLICANT = "APPLICANT", "Applicant"
        KYC_OFFICER = "KYC_OFFICER", "KYC Officer"
        ADMIN = "ADMIN", "Administrator"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.APPLICANT,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["role", "is_active"]),
            models.Index(fields=["email"]),
        ]

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"


class ConsentRecord(models.Model):
    """Records explicit applicant consent prior to processing KYC identity data."""

    class Purpose(models.TextChoices):
        KYC_PROCESSING = "KYC_PROCESSING", "KYC Document & Identity Processing"
        BIOMETRIC_SIMILARITY = "BIOMETRIC_SIMILARITY", "Facial Similarity Verification"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="consent_records",
    )
    purpose = models.CharField(
        max_length=40,
        choices=Purpose.choices,
        default=Purpose.KYC_PROCESSING,
    )
    consent_given = models.BooleanField(default=False)
    consent_version = models.CharField(max_length=32, default="v1.0")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    consented_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-consented_at"]
        indexes = [
            models.Index(fields=["user", "purpose", "consent_given"]),
        ]

    def __str__(self) -> str:
        status = "GIVEN" if self.consent_given and not self.revoked_at else "INACTIVE"
        return f"{self.user.username} - {self.purpose} ({status})"
