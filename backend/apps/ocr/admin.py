from django.contrib import admin

from .models import OCRResult


@admin.register(OCRResult)
class OCRResultAdmin(admin.ModelAdmin):
    list_display = ("id", "document", "provider_name", "status", "created_at")
    list_filter = ("status", "provider_name")
    search_fields = ("document__applicant__application_reference",)
    readonly_fields = ("id", "document", "provider_name", "status", "masked_summary", "error_details", "created_at")
