from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit_event
from apps.documents.document_service import require_kyc_consent
from apps.documents.models import KYCDocument
from apps.kyc.models import KYCApplication
from core.permissions import is_officer_or_admin

from .face_service import execute_face_comparison
from .models import FaceComparison
from .serializers import (
    DocumentLiveCompareSerializer,
    FaceComparisonSerializer,
    PanAadhaarCompareSerializer,
)


def _get_authorized_document(user, doc_id, expected_types: set[str]) -> KYCDocument:
    doc = get_object_or_404(KYCDocument.objects.select_related("applicant", "applicant__user"), pk=doc_id)
    if not is_officer_or_admin(user) and doc.applicant.user_id != user.id:
        raise PermissionDenied("You do not have permission to access this document.")
    if doc.is_deleted:
        raise ValidationError({"document_id": "Document has been deleted or purged."})
    if doc.document_type not in expected_types:
        raise ValidationError(
            {"document_id": f"Expected document type in {sorted(expected_types)}, got {doc.document_type}."}
        )
    return doc


def _get_authorized_application(user, app_id) -> KYCApplication | None:
    if not app_id:
        return None
    app = get_object_or_404(KYCApplication.objects.select_related("applicant", "applicant__user"), pk=app_id)
    if not is_officer_or_admin(user) and app.applicant.user_id != user.id:
        raise PermissionDenied("You do not have permission to modify this KYC application.")
    return app


@extend_schema(
    tags=["Face Verification"],
    summary="Compare PAN photograph vs Aadhaar photograph",
    request=PanAadhaarCompareSerializer,
    responses={200: FaceComparisonSerializer},
)
class PanVsAadhaarFaceView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "verification"

    def post(self, request):
        require_kyc_consent(request.user)
        serializer = PanAadhaarCompareSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pan_doc = _get_authorized_document(
            request.user, serializer.validated_data["pan_document_id"], {KYCDocument.DocumentType.PAN}
        )
        aadhaar_doc = _get_authorized_document(
            request.user, serializer.validated_data["aadhaar_document_id"], {KYCDocument.DocumentType.AADHAAR}
        )
        if pan_doc.applicant_id != aadhaar_doc.applicant_id:
            raise ValidationError("PAN and Aadhaar documents must belong to the same applicant.")

        kyc_app = _get_authorized_application(request.user, serializer.validated_data.get("application_id"))
        comparison = execute_face_comparison(
            comparison_type=FaceComparison.ComparisonType.PAN_VS_AADHAAR,
            source_document=pan_doc,
            target_document=aadhaar_doc,
            kyc_application=kyc_app,
        )
        http_status = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if comparison.comparison_status == FaceComparison.ComparisonStatus.UNAVAILABLE
            else status.HTTP_200_OK
        )
        log_audit_event(
            action="FACE_COMPARISON_PAN_AADHAAR",
            user=request.user,
            request=request,
            application_reference=kyc_app.application_reference if kyc_app else pan_doc.applicant.application_reference,
            target_type="FaceComparison",
            target_id=str(comparison.id),
            status_code=http_status,
            metadata={
                "comparison_status": comparison.comparison_status,
                "similarity_score": comparison.similarity_score,
            },
        )
        return Response(FaceComparisonSerializer(comparison).data, status=http_status)


class BaseDocVsLiveFaceView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    throttle_scope = "verification"
    expected_source_type: str = ""
    comparison_type: str = ""
    audit_action: str = ""

    def post(self, request):
        require_kyc_consent(request.user)
        serializer = DocumentLiveCompareSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        source_doc = _get_authorized_document(
            request.user, serializer.validated_data["document_id"], {self.expected_source_type}
        )
        live_doc = None
        if serializer.validated_data.get("live_document_id"):
            live_doc = _get_authorized_document(
                request.user,
                serializer.validated_data["live_document_id"],
                {KYCDocument.DocumentType.LIVE_PHOTO},
            )
            if live_doc.applicant_id != source_doc.applicant_id:
                raise ValidationError("Live photograph document must belong to the same applicant.")

        kyc_app = _get_authorized_application(request.user, serializer.validated_data.get("application_id"))
        comparison = execute_face_comparison(
            comparison_type=self.comparison_type,
            source_document=source_doc,
            target_document=live_doc,
            live_photo_file=serializer.validated_data.get("live_photo"),
            kyc_application=kyc_app,
        )
        http_status = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if comparison.comparison_status == FaceComparison.ComparisonStatus.UNAVAILABLE
            else status.HTTP_200_OK
        )
        log_audit_event(
            action=self.audit_action,
            user=request.user,
            request=request,
            application_reference=kyc_app.application_reference if kyc_app else source_doc.applicant.application_reference,
            target_type="FaceComparison",
            target_id=str(comparison.id),
            status_code=http_status,
            metadata={
                "comparison_status": comparison.comparison_status,
                "liveness_status": comparison.liveness_status,
                "similarity_score": comparison.similarity_score,
            },
        )
        return Response(FaceComparisonSerializer(comparison).data, status=http_status)


@extend_schema(
    tags=["Face Verification"],
    summary="Compare PAN photograph vs live applicant photograph",
    request=DocumentLiveCompareSerializer,
    responses={200: FaceComparisonSerializer},
)
class PanVsLiveFaceView(BaseDocVsLiveFaceView):
    expected_source_type = KYCDocument.DocumentType.PAN
    comparison_type = FaceComparison.ComparisonType.PAN_VS_LIVE
    audit_action = "FACE_COMPARISON_PAN_LIVE"


@extend_schema(
    tags=["Face Verification"],
    summary="Compare Aadhaar photograph vs live applicant photograph",
    request=DocumentLiveCompareSerializer,
    responses={200: FaceComparisonSerializer},
)
class AadhaarVsLiveFaceView(BaseDocVsLiveFaceView):
    expected_source_type = KYCDocument.DocumentType.AADHAAR
    comparison_type = FaceComparison.ComparisonType.AADHAAR_VS_LIVE
    audit_action = "FACE_COMPARISON_AADHAAR_LIVE"
