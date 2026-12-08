from rest_framework import serializers


class OCRTriggerSerializer(serializers.Serializer):
    document_id = serializers.UUIDField(
        required=False,
        help_text="UUID of a previously uploaded KYCDocument.",
    )
    file = serializers.ImageField(
        required=False,
        help_text="Optional direct image upload if document_id is not provided.",
    )

    def validate(self, attrs):
        if not attrs.get("document_id") and not attrs.get("file"):
            raise serializers.ValidationError("Provide either 'document_id' or an uploaded 'file'.")
        return attrs


class OCRResponseSerializer(serializers.Serializer):
    document_id = serializers.UUIDField()
    document_type = serializers.CharField()
    ocr_status = serializers.CharField()
    provider = serializers.CharField()
    extracted_fields = serializers.DictField()
    error = serializers.CharField(allow_null=True)
    disclaimer = serializers.CharField()
