from django.urls import path

from .views import (
    KYCApplicationDetailView,
    KYCApplicationListCreateView,
    KYCApplicationResultsView,
    KYCApplicationReviewView,
    KYCApplicationSubmitView,
)

urlpatterns = [
    path("applications/", KYCApplicationListCreateView.as_view(), name="kyc-application-list-create"),
    path("applications/<uuid:pk>/", KYCApplicationDetailView.as_view(), name="kyc-application-detail"),
    path("applications/<uuid:pk>/submit/", KYCApplicationSubmitView.as_view(), name="kyc-application-submit"),
    path("applications/<uuid:pk>/results/", KYCApplicationResultsView.as_view(), name="kyc-application-results"),
    path("applications/<uuid:pk>/review/", KYCApplicationReviewView.as_view(), name="kyc-application-review"),
]
