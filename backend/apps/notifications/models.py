"""Notification models for KYC lifecycle status updates."""

import uuid

from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Stores non-sensitive KYC workflow notifications for applicants and officers."""

    class EventType(models.TextChoices):
        APPLICATION_SUBMITTED = "APPLICATION_SUBMITTED", "Application Submitted"
        MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED", "Manual Review Required"
        APPLICATION_APPROVED = "APPLICATION_APPROVED", "Application Approved"
        APPLICATION_REJECTED = "APPLICATION_REJECTED", "Application Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    application_reference = models.CharField(max_length=64, blank=True, db_index=True)
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    title = models.CharField(max_length=150)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "is_read"]),
        ]

    def __str__(self) -> str:
        return f"{self.recipient.username} - {self.event_type}"
