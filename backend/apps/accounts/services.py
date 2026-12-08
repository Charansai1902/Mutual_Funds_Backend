"""Account and consent services."""

from django.utils import timezone

from apps.audit.services import get_client_ip, log_audit_event

from .models import ConsentRecord


def record_user_consent(
    *,
    user,
    purpose: str = ConsentRecord.Purpose.KYC_PROCESSING,
    consent_given: bool = True,
    consent_version: str = "v1.0",
    request=None,
) -> ConsentRecord:
    """Create or revoke a user consent record and audit the decision."""
    if not consent_given:
        ConsentRecord.objects.filter(
            user=user,
            purpose=purpose,
            consent_given=True,
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())

    record = ConsentRecord.objects.create(
        user=user,
        purpose=purpose,
        consent_given=consent_given,
        consent_version=consent_version,
        ip_address=get_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
        revoked_at=None if consent_given else timezone.now(),
    )
    log_audit_event(
        action="USER_CONSENT_RECORDED" if consent_given else "USER_CONSENT_REVOKED",
        user=user,
        request=request,
        target_type="ConsentRecord",
        target_id=str(record.id),
        status_code=201,
        metadata={"purpose": purpose, "consent_given": consent_given, "consent_version": consent_version},
    )
    return record


def has_active_kyc_consent(user) -> bool:
    """Return True when the user has an active, unrevoked KYC processing consent."""
    if not user or not user.is_authenticated:
        return False
    return ConsentRecord.objects.filter(
        user=user,
        purpose=ConsentRecord.Purpose.KYC_PROCESSING,
        consent_given=True,
        revoked_at__isnull=True,
    ).exists()
