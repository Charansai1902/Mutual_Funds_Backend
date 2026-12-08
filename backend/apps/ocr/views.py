from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.applicants.models import Applicant
from apps.audit.services import log_audit_event
from apps.documents.document_service import create_encrypted_document, require_kyc_consent
from apps.documents.models import KYCDocument
from core.permissions import is_officer_or_admin

from .ocr_service import run_document_ocr
from .serializers import OCRResponseSerializer, OCRTriggerSerializer


class BaseOCRVerifyView(APIView):
    """Base view for PAN and Aadhaar OCR extraction endpoints."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    throttle_scope = "verification"
    expected_document_type: str = ""

    def post(self, request):
        require_kyc_consent(request.user)
        serializer = OCRTriggerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        doc_id = serializer.validated_data.get("document_id")
        if doc_id:
            document = get_object_or_404(
                KYCDocument.objects.select_related("applicant", "applicant__user"),
                pk=doc_id,
            )
            if not is_officer_or_admin(request.user) and document.applicant.user_id != request.user.id:
                raise PermissionDenied("You do not have permission to run OCR on this document.")
        else:
            try:
                applicant = request.user.applicant_profile
            except Applicant.DoesNotExist as exc:
                raise ValidationError(
                    {"detail": "Applicant profile must exist before uploading a document for OCR."}
                ) from exc
            document = create_encrypted_document(
                applicant=applicant,
                document_type=self.expected_document_type,
                uploaded_file=serializer.validated_data["file"],
            )

        result = run_document_ocr(document, expected_type=self.expected_document_type)
        http_status = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if result["ocr_status"] == KYCDocument.OCRStatus.UNAVAILABLE
            else status.HTTP_200_OK
        )

        log_audit_event(
            action=f"OCR_{self.expected_document_type}_EXECUTED",
            user=request.user,
            request=request,
            application_reference=document.applicant.application_reference,
            target_type="KYCDocument",
            target_id=str(document.id),
            status_code=http_status,
            metadata={
                "ocr_status": result["ocr_status"],
                "provider": result["provider"],
                "masked_identifier": document.masked_identifier,
            },
        )
        return Response(result, status=http_status)


@extend_schema(
    tags=["OCR Verification"],
    summary="Extract permitted fields from PAN card",
    request=OCRTriggerSerializer,
    responses={200: OCRResponseSerializer},
)
class PANOCRView(BaseOCRVerifyView):
    expected_document_type = KYCDocument.DocumentType.PAN


@extend_schema(
    tags=["OCR Verification"],
    summary="Extract permitted masked fields from Aadhaar card",
    request=OCRTriggerSerializer,
    responses={200: OCRResponseSerializer},
)
class AadhaarOCRView(BaseOCRVerifyView):
    expected_document_type = KYCDocument.DocumentType.AADHAAR
