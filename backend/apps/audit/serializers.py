from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "user",
            "username",
            "action",
            "application_reference",
            "target_type",
            "target_id",
            "status_code",
            "ip_address",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields
