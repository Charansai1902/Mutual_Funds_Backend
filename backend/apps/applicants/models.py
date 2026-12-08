"""Applicant profile models with encrypted sensitive fields and reference generation."""

import uuid

from django.conf import settings
from django.db import models, transaction

from core.security import decrypt_text, encrypt_text, mask_phone


def _generate_applicant_reference() -> str:
    """Generate a unique human-readable applicant reference."""
    return f"APP-{uuid.uuid4().hex[:8].upper()}"


class Applicant(models.Model):
    """Mutual fund investor applicant profile linked one-to-one with a User."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="applicant_profile",
    )
    application_reference = models.CharField(
        max_length=32,
        unique=True,
        editable=False,
        db_index=True,
    )
    full_name = models.CharField(max_length=255)
    date_of_birth = models.DateField(null=True, blank=True)
    contact_email = models.EmailField(blank=True)
    phone_encrypted = models.TextField(blank=True)
    phone_masked = models.CharField(max_length=32, blank=True)
    address_encrypted = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["application_reference"]),
            models.Index(fields=["full_name"]),
        ]

    def save(self, *args, **kwargs):
        if not self.application_reference:
            with transaction.atomic():
                last_count = Applicant.objects.count() + 1
                candidate = f"APP-{last_count:06d}"
                while Applicant.objects.filter(application_reference=candidate).exists():
                    candidate = _generate_applicant_reference()
                self.application_reference = candidate
        if not self.contact_email and self.user_id:
            self.contact_email = self.user.email
        super().save(*args, **kwargs)

    @property
    def phone_number(self) -> str:
        return decrypt_text(self.phone_encrypted)

    @phone_number.setter
    def phone_number(self, value: str):
        cleaned = (value or "").strip()
        self.phone_encrypted = encrypt_text(cleaned)
        self.phone_masked = mask_phone(cleaned)

    @property
    def address(self) -> str:
        return decrypt_text(self.address_encrypted)

    @address.setter
    def address(self, value: str):
        self.address_encrypted = encrypt_text((value or "").strip())

    def __str__(self) -> str:
        return f"{self.application_reference} - {self.full_name}"
