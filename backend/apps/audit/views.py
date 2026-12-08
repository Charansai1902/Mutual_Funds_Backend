from drf_spectacular.utils import extend_schema
from rest_framework import generics

from core.permissions import IsKYCOfficerOrAdmin

from .models import AuditLog
from .serializers import AuditLogSerializer


@extend_schema(
    tags=["Audit & Dashboard"],
    summary="List audit logs",
    description="Retrieve non-sensitive KYC audit trail entries. Restricted to KYC officers and administrators.",
)
class AuditLogListView(generics.ListAPIView):
    queryset = AuditLog.objects.select_related("user").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsKYCOfficerOrAdmin]
    filterset_fields = ["action", "application_reference", "target_type", "status_code"]
    search_fields = ["action", "application_reference", "user__username"]
    ordering_fields = ["created_at", "action"]
