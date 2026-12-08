from django.contrib import admin

from .models import KYCDocument


@admin.register(KYCDocument)
class KYCDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "applicant",
        "document_type",
        "masked_identifier",
        "ocr_status",
        "verification_status",
        "is_deleted",
        "uploaded_at",
    )
    list_filter = ("document_type", "ocr_status", "verification_status", "is_deleted")
    search_fields = ("applicant__application_reference", "masked_identifier", "sha256_checksum")
    readonly_fields = (
        "id",
        "mime_type",
        "file_size",
        "sha256_checksum",
        "masked_identifier",
        "quality_metadata",
        "uploaded_at",
        "updated_at",
        "purged_at",
    )
    exclude = ("extracted_fields_encrypted",)
