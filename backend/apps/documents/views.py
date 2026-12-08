from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.applicants.models import Applicant
from apps.audit.services import log_audit_event
from core.permissions import IsOwnerOrKYCOfficerOrAdmin, is_officer_or_admin

from .document_service import create_encrypted_document, purge_document, require_kyc_consent
from .models import KYCDocument
from .serializers import KYCDocumentSerializer, KYCDocumentUploadSerializer


@extend_schema(
    tags=["Documents"],
    summary="Upload KYC document (PAN, Aadhaar, or live photo)",
    request=KYCDocumentUploadSerializer,
    responses={201: KYCDocumentSerializer},
)
class DocumentUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "verification"

    def post(self, request):
        require_kyc_consent(request.user)
        try:
            applicant = request.user.applicant_profile
        except Applicant.DoesNotExist as exc:
            raise ValidationError(
                {"detail": "Applicant profile must be created via POST /api/v1/applicants/ before uploading documents."}
            ) from exc

        serializer = KYCDocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        doc = create_encrypted_document(
            applicant=applicant,
            document_type=serializer.validated_data["document_type"],
            uploaded_file=serializer.validated_data["file"],
        )

        log_audit_event(
            action="DOCUMENT_UPLOADED",
            user=request.user,
            request=request,
            application_reference=applicant.application_reference,
            target_type="KYCDocument",
            target_id=str(doc.id),
            status_code=status.HTTP_201_CREATED,
            metadata={
                "document_type": doc.document_type,
                "mime_type": doc.mime_type,
                "file_size": doc.file_size,
                "is_encrypted": doc.is_encrypted,
            },
        )
        return Response(KYCDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Documents"], summary="List uploaded KYC documents")
class DocumentListView(generics.ListAPIView):
    serializer_class = KYCDocumentSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["document_type", "ocr_status", "verification_status", "is_deleted"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return KYCDocument.objects.none()
        qs = KYCDocument.objects.select_related("applicant", "applicant__user").filter(is_deleted=False)
        if is_officer_or_admin(self.request.user):
            return qs
        return qs.filter(applicant__user=self.request.user)


@extend_schema(tags=["Documents"], summary="Retrieve or delete a KYC document")
class DocumentDetailView(generics.RetrieveDestroyAPIView):
    queryset = KYCDocument.objects.select_related("applicant", "applicant__user")
    serializer_class = KYCDocumentSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrKYCOfficerOrAdmin]

    def perform_destroy(self, instance):
        purge_document(instance)
        log_audit_event(
            action="DOCUMENT_PURGED",
            user=self.request.user,
            request=self.request,
            application_reference=instance.applicant.application_reference,
            target_type="KYCDocument",
            target_id=str(instance.id),
            status_code=status.HTTP_204_NO_CONTENT,
            metadata={"document_type": instance.document_type},
        )
