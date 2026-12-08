from django.urls import path

from .views import ApplicantDetailView, ApplicantListCreateView, ApplicantMeView

urlpatterns = [
    path("", ApplicantListCreateView.as_view(), name="applicant-list-create"),
    path("me/", ApplicantMeView.as_view(), name="applicant-me"),
    path("<uuid:pk>/", ApplicantDetailView.as_view(), name="applicant-detail"),
]
