"""Audit logging service with automatic metadata sanitization."""

import logging
from typing import Any

from core.security import sanitize_metadata

from .models import AuditLog

logger = logging.getLogger(__name__)


def get_client_ip(request) -> str | None:
    """Extract client IP address from DRF/Django request safely."""
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_audit_event(
    *,
    action: str,
    user=None,
    request=None,
    application_reference: str = "",
    target_type: str = "",
    target_id: str = "",
    status_code: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Create a sanitized AuditLog entry without storing sensitive identity data."""
    safe_metadata = sanitize_metadata(metadata or {})
    ip_address = get_client_ip(request)
    entry = AuditLog.objects.create(
        user=user if (user and getattr(user, "is_authenticated", False)) else None,
        action=action,
        application_reference=application_reference or "",
        target_type=target_type or "",
        target_id=str(target_id) if target_id else "",
        status_code=status_code,
        ip_address=ip_address,
        metadata=safe_metadata,
    )
    logger.info(
        "AUDIT action=%s app_ref=%s target=%s:%s status=%s",
        action,
        application_reference or "-",
        target_type or "-",
        target_id or "-",
        status_code or "-",
    )
    return entry
