from rest_framework import serializers

from .models import FaceComparison


class PanAadhaarCompareSerializer(serializers.Serializer):
    pan_document_id = serializers.UUIDField()
    aadhaar_document_id = serializers.UUIDField()
    application_id = serializers.UUIDField(required=False, allow_null=True)


class DocumentLiveCompareSerializer(serializers.Serializer):
    document_id = serializers.UUIDField(help_text="UUID of the uploaded PAN or Aadhaar KYCDocument.")
    live_document_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text="Optional UUID of a previously uploaded LIVE_PHOTO KYCDocument.",
    )
    live_photo = serializers.ImageField(
        required=False,
        allow_null=True,
        help_text="Real-time/live photograph image file captured by the frontend.",
    )
    application_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        if not attrs.get("live_document_id") and not attrs.get("live_photo"):
            raise serializers.ValidationError("Provide either 'live_photo' file or 'live_document_id'.")
        return attrs


class FaceComparisonSerializer(serializers.ModelSerializer):
    disclaimer = serializers.SerializerMethodField()

    class Meta:
        model = FaceComparison
        fields = [
            "id",
            "kyc_application",
            "comparison_type",
            "source_document",
            "target_document",
            "similarity_score",
            "comparison_status",
            "liveness_status",
            "provider_name",
            "quality_report",
            "error_details",
            "disclaimer",
            "created_at",
        ]
        read_only_fields = fields

    def get_disclaimer(self, obj) -> str:
        from .face_service import FACE_DISCLAIMER

        return FACE_DISCLAIMER
