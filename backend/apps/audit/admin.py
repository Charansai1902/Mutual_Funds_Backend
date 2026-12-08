from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "application_reference", "user", "status_code", "ip_address")
    list_filter = ("action", "status_code")
    search_fields = ("action", "application_reference", "user__username")
    readonly_fields = (
        "id",
        "user",
        "action",
        "application_reference",
        "target_type",
        "target_id",
        "status_code",
        "ip_address",
        "metadata",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
