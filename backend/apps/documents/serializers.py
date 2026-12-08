from rest_framework import serializers

from .models import KYCDocument


class KYCDocumentUploadSerializer(serializers.Serializer):
    document_type = serializers.ChoiceField(choices=KYCDocument.DocumentType.choices)
    file = serializers.ImageField(
        help_text="Image file (JPEG, PNG, or WEBP) of PAN, Aadhaar, or live applicant photograph."
    )


class KYCDocumentSerializer(serializers.ModelSerializer):
    applicant_reference = serializers.CharField(source="applicant.application_reference", read_only=True)
    extracted_summary = serializers.SerializerMethodField()

    class Meta:
        model = KYCDocument
        fields = [
            "id",
            "applicant",
            "applicant_reference",
            "document_type",
            "mime_type",
            "file_size",
            "sha256_checksum",
            "is_encrypted",
            "ocr_status",
            "verification_status",
            "masked_identifier",
            "extracted_summary",
            "quality_metadata",
            "retention_expires_at",
            "is_deleted",
            "uploaded_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_extracted_summary(self, obj) -> dict:
        if obj.is_deleted or not obj.extracted_fields_encrypted:
            return {}
        try:
            fields = obj.extracted_fields
        except ValueError:
            return {}
        return {
            key: value
            for key, value in fields.items()
            if key in {"display_name", "father_name", "date_of_birth", "year_of_birth", "gender", "masked_pan", "masked_aadhaar"}
        }
