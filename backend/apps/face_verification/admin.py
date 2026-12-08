from django.contrib import admin

from .models import FaceComparison


@admin.register(FaceComparison)
class FaceComparisonAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "kyc_application",
        "comparison_type",
        "similarity_score",
        "comparison_status",
        "liveness_status",
        "provider_name",
        "created_at",
    )
    list_filter = ("comparison_type", "comparison_status", "liveness_status", "provider_name")
    search_fields = ("kyc_application__application_reference",)
    readonly_fields = ("id", "created_at")
