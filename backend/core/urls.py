"""Root URL configuration for the Mutual Fund KYC Verification Backend."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    # OpenAPI / Swagger Documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Versioned REST API v1
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/applicants/", include("apps.applicants.urls")),
    path("api/v1/documents/", include("apps.documents.urls")),
    path("api/v1/verification/ocr/", include("apps.ocr.urls")),
    path("api/v1/verification/face/", include("apps.face_verification.urls")),
    path("api/v1/verification/name/", include("apps.name_matching.urls")),
    path("api/v1/kyc/", include("apps.kyc.urls")),
    path("api/v1/dashboard/", include("apps.kyc.dashboard_urls")),
    path("api/v1/audit/", include("apps.audit.urls")),
]
