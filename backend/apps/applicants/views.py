from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.audit.services import log_audit_event
from core.permissions import IsOwnerOrKYCOfficerOrAdmin, is_officer_or_admin

from .models import Applicant
from .serializers import ApplicantSerializer


@extend_schema(tags=["Applicants"])
class ApplicantListCreateView(generics.ListCreateAPIView):
    serializer_class = ApplicantSerializer
    permission_classes = [permissions.IsAuthenticated]
    search_fields = ["application_reference", "full_name", "contact_email"]
    ordering_fields = ["created_at", "full_name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Applicant.objects.none()
        user = self.request.user
        qs = Applicant.objects.select_related("user")
        if is_officer_or_admin(user):
            return qs
        return qs.filter(user=user)

    def perform_create(self, serializer):
        if Applicant.objects.filter(user=self.request.user).exists():
            raise ValidationError({"detail": "Applicant profile already exists for this user."})
        applicant = serializer.save(user=self.request.user)
        log_audit_event(
            action="APPLICANT_CREATED",
            user=self.request.user,
            request=self.request,
            application_reference=applicant.application_reference,
            target_type="Applicant",
            target_id=str(applicant.id),
            status_code=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=["Applicants"],
    summary="Get current user's applicant profile",
)
class ApplicantMeView(generics.RetrieveAPIView):
    serializer_class = ApplicantSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        try:
            return Applicant.objects.select_related("user").get(user=self.request.user)
        except Applicant.DoesNotExist as exc:
            raise NotFound("Applicant profile has not been created yet.") from exc


@extend_schema(tags=["Applicants"])
class ApplicantDetailView(generics.RetrieveUpdateAPIView):
    queryset = Applicant.objects.select_related("user")
    serializer_class = ApplicantSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrKYCOfficerOrAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def perform_update(self, serializer):
        applicant = serializer.save()
        log_audit_event(
            action="APPLICANT_UPDATED",
            user=self.request.user,
            request=self.request,
            application_reference=applicant.application_reference,
            target_type="Applicant",
            target_id=str(applicant.id),
            status_code=status.HTTP_200_OK,
        )
