"""End-to-end KYC verification orchestrator and official provider interfaces."""

from abc import ABC, abstractmethod
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.documents.document_service import create_encrypted_document
from apps.documents.models import KYCDocument
from apps.face_verification.face_service import execute_face_comparison
from apps.face_verification.models import FaceComparison
from apps.name_matching.models import NameComparison
from apps.name_matching.name_matching_service import execute_pan_name_comparison
from apps.notifications.models import Notification
from apps.notifications.services import send_kyc_notification
from apps.ocr.ocr_service import run_document_ocr

from .models import KYCApplication


COMPLIANCE_DISCLAIMER = (
    "Automated OCR, facial similarity, and name matching assist preliminary KYC review only. "
    "They do not verify official PAN/Aadhaar authenticity with NSDL/Protean/UIDAI/KRA or prove liveness."
)


class OfficialKYCProvider(ABC):
    """Interface for future authorized KRA / NSDL / Protean / UIDAI offline verification providers."""

    name: str = "unconfigured"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if authorized credentials and endpoints are configured."""

    @abstractmethod
    def verify_application(self, application: KYCApplication) -> dict[str, Any]:
        """Run official verification against an authorized provider."""


class UnconfiguredOfficialKYCProvider(OfficialKYCProvider):
    name = "none"

    def is_configured(self) -> bool:
        return False

    def verify_application(self, application: KYCApplication) -> dict[str, Any]:
        return {
            "provider": self.name,
            "status": "NOT_CONFIGURED",
            "detail": "No authorized KRA/UIDAI/NSDL verification provider credentials are configured.",
        }


def _aggregate_overall_decision(
    face_results: dict[str, FaceComparison],
    name_result: NameComparison | None,
) -> tuple[str, str]:
    """
    Determine (application_status, overall_decision) conservatively.
    Automated checks NEVER auto-approve mutual fund KYC.
    """
    face_statuses = [comp.comparison_status for comp in face_results.values()]
    name_status = name_result.match_status if name_result else NameComparison.MatchStatus.PENDING

    if any(
        st in {FaceComparison.ComparisonStatus.MISMATCH}
        for st in face_statuses
    ) or name_status == NameComparison.MatchStatus.MISMATCH:
        return KYCApplication.Status.MANUAL_REVIEW, KYCApplication.OverallDecision.MANUAL_REVIEW

    if any(
        st
        in {
            FaceComparison.ComparisonStatus.MANUAL_REVIEW,
            FaceComparison.ComparisonStatus.FAILED,
            FaceComparison.ComparisonStatus.UNAVAILABLE,
            FaceComparison.ComparisonStatus.PENDING,
        }
        for st in face_statuses
    ) or name_status in {
        NameComparison.MatchStatus.MANUAL_REVIEW,
        NameComparison.MatchStatus.FAILED,
        NameComparison.MatchStatus.UNAVAILABLE,
        NameComparison.MatchStatus.PENDING,
    }:
        return KYCApplication.Status.MANUAL_REVIEW, KYCApplication.OverallDecision.MANUAL_REVIEW

    # All automated checks passed, still requires human officer / authorized KRA review
    return KYCApplication.Status.UNDER_REVIEW, KYCApplication.OverallDecision.RECOMMENDED_REVIEW


@transaction.atomic
def submit_and_verify_application(
    application: KYCApplication,
    *,
    live_photo_file=None,
) -> KYCApplication:
    """Execute document OCR, all three face comparisons, and PAN name matching for an application."""
    if application.status in {KYCApplication.Status.APPROVED, KYCApplication.Status.REJECTED}:
        raise ValidationError("This KYC application has already received a final decision.")

    if live_photo_file is not None:
        live_doc = create_encrypted_document(
            applicant=application.applicant,
            document_type=KYCDocument.DocumentType.LIVE_PHOTO,
            uploaded_file=live_photo_file,
        )
        application.live_document = live_doc
        application.save(update_fields=["live_document", "updated_at"])

    if not application.pan_document or not application.aadhaar_document or not application.live_document:
        raise ValidationError(
            "PAN document, Aadhaar document, and live applicant photograph are all required before submission."
        )

    for doc in (application.pan_document, application.aadhaar_document, application.live_document):
        if doc.is_deleted:
            raise ValidationError("One or more linked documents have been deleted or purged.")

    # 1. Run OCR on PAN & Aadhaar if not already completed
    if application.pan_document.ocr_status != KYCDocument.OCRStatus.COMPLETED:
        run_document_ocr(application.pan_document, expected_type=KYCDocument.DocumentType.PAN)
    if application.aadhaar_document.ocr_status != KYCDocument.OCRStatus.COMPLETED:
        run_document_ocr(application.aadhaar_document, expected_type=KYCDocument.DocumentType.AADHAAR)

    # 2. Run all three face comparisons
    pan_aadhaar = execute_face_comparison(
        comparison_type=FaceComparison.ComparisonType.PAN_VS_AADHAAR,
        source_document=application.pan_document,
        target_document=application.aadhaar_document,
        kyc_application=application,
    )
    pan_live = execute_face_comparison(
        comparison_type=FaceComparison.ComparisonType.PAN_VS_LIVE,
        source_document=application.pan_document,
        target_document=application.live_document,
        kyc_application=application,
    )
    aadhaar_live = execute_face_comparison(
        comparison_type=FaceComparison.ComparisonType.AADHAAR_VS_LIVE,
        source_document=application.aadhaar_document,
        target_document=application.live_document,
        kyc_application=application,
    )

    # 3. Run entered name vs PAN display name comparison
    entered_name = application.entered_name or application.applicant.full_name
    name_comp = execute_pan_name_comparison(
        entered_name=entered_name,
        pan_document=application.pan_document,
        kyc_application=application,
    )

    # 4. Aggregate conservative status & decision
    new_status, overall_decision = _aggregate_overall_decision(
        {
            "pan_vs_aadhaar": pan_aadhaar,
            "pan_vs_live": pan_live,
            "aadhaar_vs_live": aadhaar_live,
        },
        name_comp,
    )

    application.entered_name = entered_name
    application.status = new_status
    application.overall_decision = overall_decision
    application.submitted_at = timezone.now()
    application.save(
        update_fields=[
            "entered_name",
            "status",
            "overall_decision",
            "submitted_at",
            "updated_at",
        ]
    )

    event_type = (
        Notification.EventType.MANUAL_REVIEW_REQUIRED
        if new_status == KYCApplication.Status.MANUAL_REVIEW
        else Notification.EventType.APPLICATION_SUBMITTED
    )
    send_kyc_notification(
        recipient=application.applicant.user,
        application_reference=application.application_reference,
        event_type=event_type,
        title=f"KYC Application {application.application_reference} Submitted",
        message=f"Your KYC application status is now {new_status} pending officer review.",
    )
    return application


def build_application_results_payload(application: KYCApplication) -> dict[str, Any]:
    """Build the standardized KYC results payload with real latest comparison outcomes."""
    def _latest_face(comp_type: str) -> FaceComparison | None:
        return application.face_comparisons.filter(comparison_type=comp_type).order_by("-created_at").first()

    def _face_entry(comp: FaceComparison | None, include_liveness: bool = False) -> dict[str, Any]:
        if comp is None:
            data = {"score": None, "status": "PENDING"}
            if include_liveness:
                data["liveness_status"] = "NOT_CONFIGURED"
            return data
        data = {
            "score": comp.similarity_score,
            "status": comp.comparison_status,
        }
        if include_liveness:
            data["liveness_status"] = comp.liveness_status
        if comp.error_details:
            data["error"] = comp.error_details
        return data

    pan_aadhaar = _latest_face(FaceComparison.ComparisonType.PAN_VS_AADHAAR)
    pan_live = _latest_face(FaceComparison.ComparisonType.PAN_VS_LIVE)
    aadhaar_live = _latest_face(FaceComparison.ComparisonType.AADHAAR_VS_LIVE)
    name_comp = application.name_comparisons.order_by("-created_at").first()

    if name_comp is None:
        name_payload = {
            "entered_name": application.entered_name or None,
            "pan_display_name": None,
            "similarity_score": None,
            "status": "PENDING",
        }
    else:
        name_payload = {
            "entered_name": name_comp.entered_name,
            "pan_display_name": name_comp.extracted_pan_name or None,
            "similarity_score": name_comp.similarity_score,
            "status": name_comp.match_status,
        }
        if name_comp.error_details:
            name_payload["error"] = name_comp.error_details

    official_status = UnconfiguredOfficialKYCProvider().verify_application(application)

    return {
        "id": str(application.id),
        "application_id": application.application_reference,
        "application_status": application.status,
        "face_comparisons": {
            "pan_vs_aadhaar": _face_entry(pan_aadhaar, include_liveness=False),
            "pan_vs_live": _face_entry(pan_live, include_liveness=True),
            "aadhaar_vs_live": _face_entry(aadhaar_live, include_liveness=True),
        },
        "name_comparison": name_payload,
        "overall_decision": application.overall_decision,
        "final_decision": application.final_decision,
        "official_verification": official_status,
        "disclaimer": COMPLIANCE_DISCLAIMER,
    }
