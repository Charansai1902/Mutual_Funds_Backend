from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.applicants.models import Applicant
from apps.audit.services import log_audit_event
from apps.documents.document_service import require_kyc_consent
from apps.documents.models import KYCDocument
from apps.notifications.models import Notification
from apps.notifications.services import send_kyc_notification
from core.permissions import IsKYCOfficerOrAdmin, IsOwnerOrKYCOfficerOrAdmin, is_officer_or_admin

from .kyc_verification_service import build_application_results_payload, submit_and_verify_application
from .models import KYCApplication
from .serializers import (
    DashboardSummarySerializer,
    KYCApplicationCreateSerializer,
    KYCApplicationDetailSerializer,
    KYCResultsSerializer,
    KYCReviewSerializer,
    KYCSubmitSerializer,
)


def _resolve_owned_doc(applicant: Applicant, doc_id, expected_type: str):
    if not doc_id:
        return None
    doc = get_object_or_404(KYCDocument, pk=doc_id)
    if doc.applicant_id != applicant.id:
        raise PermissionDenied("Attached document does not belong to this applicant.")
    if doc.is_deleted:
        raise ValidationError("Cannot attach a deleted or purged document.")
    if doc.document_type != expected_type:
        raise ValidationError(f"Expected {expected_type} document, got {doc.document_type}.")
    return doc


@extend_schema(tags=["KYC Applications"])
class KYCApplicationListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["status", "overall_decision", "final_decision"]
    search_fields = ["application_reference", "applicant__full_name", "applicant__application_reference"]
    ordering_fields = ["created_at", "submitted_at", "status"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return KYCApplicationCreateSerializer
        return KYCApplicationDetailSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return KYCApplication.objects.none()
        qs = KYCApplication.objects.select_related("applicant", "applicant__user", "assigned_officer")
        if is_officer_or_admin(self.request.user):
            return qs
        return qs.filter(applicant__user=self.request.user)

    def create(self, request, *args, **kwargs):
        require_kyc_consent(request.user)
        try:
            applicant = request.user.applicant_profile
        except Applicant.DoesNotExist as exc:
            raise ValidationError(
                {"detail": "Applicant profile must be created via POST /api/v1/applicants/ first."}
            ) from exc

        serializer = KYCApplicationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        pan_doc = _resolve_owned_doc(
            applicant, serializer.validated_data.get("pan_document_id"), KYCDocument.DocumentType.PAN
        )
        aadhaar_doc = _resolve_owned_doc(
            applicant, serializer.validated_data.get("aadhaar_document_id"), KYCDocument.DocumentType.AADHAAR
        )
        live_doc = _resolve_owned_doc(
            applicant, serializer.validated_data.get("live_document_id"), KYCDocument.DocumentType.LIVE_PHOTO
        )

        app = KYCApplication.objects.create(
            applicant=applicant,
            pan_document=pan_doc,
            aadhaar_document=aadhaar_doc,
            live_document=live_doc,
            entered_name=serializer.validated_data.get("entered_name") or applicant.full_name,
        )

        log_audit_event(
            action="KYC_APPLICATION_CREATED",
            user=request.user,
            request=request,
            application_reference=app.application_reference,
            target_type="KYCApplication",
            target_id=str(app.id),
            status_code=status.HTTP_201_CREATED,
        )
        return Response(KYCApplicationDetailSerializer(app).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["KYC Applications"], summary="Get KYC application details")
class KYCApplicationDetailView(generics.RetrieveAPIView):
    queryset = KYCApplication.objects.select_related("applicant", "applicant__user", "assigned_officer")
    serializer_class = KYCApplicationDetailSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrKYCOfficerOrAdmin]


@extend_schema(
    tags=["KYC Applications"],
    summary="Submit KYC application and run verification pipeline",
    request=KYCSubmitSerializer,
    responses={200: KYCResultsSerializer},
)
class KYCApplicationSubmitView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrKYCOfficerOrAdmin]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    throttle_scope = "verification"

    def post(self, request, pk):
        require_kyc_consent(request.user)
        application = get_object_or_404(
            KYCApplication.objects.select_related("applicant", "applicant__user"),
            pk=pk,
        )
        self.check_object_permissions(request, application)

        serializer = KYCSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        updated_app = submit_and_verify_application(
            application,
            live_photo_file=serializer.validated_data.get("live_photo"),
        )
        payload = build_application_results_payload(updated_app)

        log_audit_event(
            action="KYC_APPLICATION_SUBMITTED",
            user=request.user,
            request=request,
            application_reference=updated_app.application_reference,
            target_type="KYCApplication",
            target_id=str(updated_app.id),
            status_code=status.HTTP_200_OK,
            metadata={
                "status": updated_app.status,
                "overall_decision": updated_app.overall_decision,
            },
        )
        return Response(payload, status=status.HTTP_200_OK)


@extend_schema(
    tags=["KYC Applications"],
    summary="Get KYC verification comparison results",
    responses={200: KYCResultsSerializer},
)
class KYCApplicationResultsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrKYCOfficerOrAdmin]

    def get(self, request, pk):
        application = get_object_or_404(
            KYCApplication.objects.select_related("applicant", "applicant__user"),
            pk=pk,
        )
        self.check_object_permissions(request, application)
        return Response(build_application_results_payload(application), status=status.HTTP_200_OK)


@extend_schema(
    tags=["KYC Applications"],
    summary="Officer review and final KYC decision",
    request=KYCReviewSerializer,
    responses={200: KYCApplicationDetailSerializer},
)
class KYCApplicationReviewView(APIView):
    permission_classes = [IsKYCOfficerOrAdmin]

    def post(self, request, pk):
        application = get_object_or_404(
            KYCApplication.objects.select_related("applicant", "applicant__user"),
            pk=pk,
        )
        serializer = KYCReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        decision = serializer.validated_data["decision"]
        notes = serializer.validated_data.get("review_notes", "")

        application.assigned_officer = request.user
        application.final_decision = decision
        application.review_notes = notes
        application.reviewed_at = timezone.now()

        if decision == KYCApplication.FinalDecision.APPROVED:
            application.status = KYCApplication.Status.APPROVED
            application.overall_decision = KYCApplication.OverallDecision.APPROVED
            notif_event = Notification.EventType.APPLICATION_APPROVED
        elif decision == KYCApplication.FinalDecision.REJECTED:
            application.status = KYCApplication.Status.REJECTED
            application.overall_decision = KYCApplication.OverallDecision.REJECTED
            notif_event = Notification.EventType.APPLICATION_REJECTED
        else:
            application.status = KYCApplication.Status.MANUAL_REVIEW
            application.overall_decision = KYCApplication.OverallDecision.MANUAL_REVIEW
            notif_event = Notification.EventType.MANUAL_REVIEW_REQUIRED

        application.save(
            update_fields=[
                "assigned_officer",
                "final_decision",
                "review_notes",
                "reviewed_at",
                "status",
                "overall_decision",
                "updated_at",
            ]
        )

        send_kyc_notification(
            recipient=application.applicant.user,
            application_reference=application.application_reference,
            event_type=notif_event,
            title=f"KYC Application {application.application_reference} Reviewed",
            message=f"Final review status: {application.final_decision}.",
        )

        log_audit_event(
            action="KYC_APPLICATION_REVIEWED",
            user=request.user,
            request=request,
            application_reference=application.application_reference,
            target_type="KYCApplication",
            target_id=str(application.id),
            status_code=status.HTTP_200_OK,
            metadata={"final_decision": decision, "status": application.status},
        )
        return Response(KYCApplicationDetailSerializer(application).data, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Audit & Dashboard"],
    summary="Officer dashboard summary metrics",
    responses={200: DashboardSummarySerializer},
)
class DashboardSummaryView(APIView):
    permission_classes = [IsKYCOfficerOrAdmin]
    serializer_class = DashboardSummarySerializer

    def get(self, request):
        status_counts = {
            row["status"]: row["count"]
            for row in KYCApplication.objects.values("status").annotate(count=Count("id"))
        }
        decision_counts = {
            row["final_decision"]: row["count"]
            for row in KYCApplication.objects.values("final_decision").annotate(count=Count("id"))
        }
        return Response(
            {
                "total_applicants": Applicant.objects.count(),
                "total_documents": KYCDocument.objects.filter(is_deleted=False).count(),
                "total_applications": KYCApplication.objects.count(),
                "status_breakdown": status_counts,
                "final_decision_breakdown": decision_counts,
                "pending_review_count": KYCApplication.objects.filter(
                    status__in=[
                        KYCApplication.Status.SUBMITTED,
                        KYCApplication.Status.UNDER_REVIEW,
                        KYCApplication.Status.MANUAL_REVIEW,
                    ]
                ).count(),
            },
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=["Audit & Dashboard"],
    summary="Officer dashboard applications queue",
)
class DashboardApplicationsView(generics.ListAPIView):
    queryset = KYCApplication.objects.select_related("applicant", "assigned_officer").all()
    serializer_class = KYCApplicationDetailSerializer
    permission_classes = [IsKYCOfficerOrAdmin]
    filterset_fields = ["status", "overall_decision", "final_decision"]
    search_fields = ["application_reference", "applicant__application_reference", "applicant__full_name"]
    ordering_fields = ["created_at", "submitted_at", "reviewed_at"]
