from django.contrib import admin

from .models import Applicant


@admin.register(Applicant)
class ApplicantAdmin(admin.ModelAdmin):
    list_display = ("application_reference", "full_name", "contact_email", "phone_masked", "created_at")
    search_fields = ("application_reference", "full_name", "contact_email", "user__username")
    readonly_fields = ("application_reference", "phone_masked", "created_at", "updated_at")
    exclude = ("phone_encrypted", "address_encrypted")
