from django.contrib import admin

from .models import NameComparison


@admin.register(NameComparison)
class NameComparisonAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "kyc_application",
        "entered_name",
        "extracted_pan_name",
        "similarity_score",
        "match_status",
        "created_at",
    )
    list_filter = ("match_status",)
    search_fields = ("kyc_application__application_reference", "entered_name", "extracted_pan_name")
    readonly_fields = ("id", "created_at")
