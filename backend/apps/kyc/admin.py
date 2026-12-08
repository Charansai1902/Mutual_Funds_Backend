from django.contrib import admin

from .models import KYCApplication


@admin.register(KYCApplication)
class KYCApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "application_reference",
        "applicant",
        "status",
        "overall_decision",
        "final_decision",
        "assigned_officer",
        "submitted_at",
        "reviewed_at",
    )
    list_filter = ("status", "overall_decision", "final_decision")
    search_fields = ("application_reference", "applicant__application_reference", "applicant__full_name")
    readonly_fields = ("id", "application_reference", "created_at", "updated_at")
