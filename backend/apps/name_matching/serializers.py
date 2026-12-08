from rest_framework import serializers

from .models import NameComparison


class PANNameVerifySerializer(serializers.Serializer):
    entered_name = serializers.CharField(max_length=255)
    pan_document_id = serializers.UUIDField(required=False, allow_null=True)
    pan_display_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    application_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        if not attrs.get("pan_document_id") and not (attrs.get("pan_display_name") or "").strip():
            raise serializers.ValidationError("Provide either 'pan_document_id' or 'pan_display_name'.")
        return attrs


class NameComparisonSerializer(serializers.ModelSerializer):
    class Meta:
        model = NameComparison
        fields = [
            "id",
            "kyc_application",
            "entered_name",
            "extracted_pan_name",
            "normalized_entered_name",
            "normalized_pan_name",
            "similarity_score",
            "match_status",
            "match_details",
            "error_details",
            "created_at",
        ]
        read_only_fields = fields
