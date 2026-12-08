"""Notification service and provider interface for KYC workflow alerts."""

from abc import ABC, abstractmethod

from .models import Notification


class NotificationProvider(ABC):
    """Interface for future email/SMS/webhook notification adapters."""

    @abstractmethod
    def dispatch(self, notification: Notification) -> None:
        """Deliver a notification through an external channel."""


class InAppNotificationProvider(NotificationProvider):
    """Default local provider storing notifications in the database only."""

    def dispatch(self, notification: Notification) -> None:
        return None


def send_kyc_notification(
    *,
    recipient,
    event_type: str,
    title: str,
    message: str,
    application_reference: str = "",
    provider: NotificationProvider | None = None,
) -> Notification:
    """Create and optionally dispatch a non-sensitive KYC notification."""
    notification = Notification.objects.create(
        recipient=recipient,
        event_type=event_type,
        title=title,
        message=message,
        application_reference=application_reference,
    )
    active_provider = provider or InAppNotificationProvider()
    active_provider.dispatch(notification)
    return notification
