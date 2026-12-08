from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_audit_event
from apps.documents.document_service import require_kyc_consent
from apps.documents.models import KYCDocument
from apps.kyc.models import KYCApplication
from core.permissions import is_officer_or_admin

from .models import NameComparison
from .name_matching_service import execute_pan_name_comparison
from .serializers import NameComparisonSerializer, PANNameVerifySerializer


@extend_schema(
    tags=["Name Verification"],
    summary="Compare applicant-entered name against PAN display name",
    request=PANNameVerifySerializer,
    responses={200: NameComparisonSerializer},
)
class PANNameMatchView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "verification"

    def post(self, request):
        require_kyc_consent(request.user)
        serializer = PANNameVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pan_doc = None
        pan_doc_id = serializer.validated_data.get("pan_document_id")
        if pan_doc_id:
            pan_doc = get_object_or_404(
                KYCDocument.objects.select_related("applicant", "applicant__user"),
                pk=pan_doc_id,
            )
            if not is_officer_or_admin(request.user) and pan_doc.applicant.user_id != request.user.id:
                raise PermissionDenied("You do not have permission to access this PAN document.")
            if pan_doc.document_type != KYCDocument.DocumentType.PAN:
                raise ValidationError({"pan_document_id": "Document must be of type PAN."})

        kyc_app = None
        app_id = serializer.validated_data.get("application_id")
        if app_id:
            kyc_app = get_object_or_404(
                KYCApplication.objects.select_related("applicant", "applicant__user"),
                pk=app_id,
            )
            if not is_officer_or_admin(request.user) and kyc_app.applicant.user_id != request.user.id:
                raise PermissionDenied("You do not have permission to access this KYC application.")

        comparison = execute_pan_name_comparison(
            entered_name=serializer.validated_data["entered_name"],
            pan_document=pan_doc,
            pan_display_name=serializer.validated_data.get("pan_display_name", ""),
            kyc_application=kyc_app,
        )
        http_status = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if comparison.match_status == NameComparison.MatchStatus.UNAVAILABLE
            else status.HTTP_200_OK
        )
        app_ref = (
            kyc_app.application_reference
            if kyc_app
            else (pan_doc.applicant.application_reference if pan_doc else "")
        )
        log_audit_event(
            action="NAME_COMPARISON_PAN",
            user=request.user,
            request=request,
            application_reference=app_ref,
            target_type="NameComparison",
            target_id=str(comparison.id),
            status_code=http_status,
            metadata={
                "match_status": comparison.match_status,
                "similarity_score": comparison.similarity_score,
            },
        )
        return Response(NameComparisonSerializer(comparison).data, status=http_status)
