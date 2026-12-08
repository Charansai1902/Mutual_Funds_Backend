from django.urls import path

from .views import DashboardApplicationsView, DashboardSummaryView

urlpatterns = [
    path("summary/", DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("applications/", DashboardApplicationsView.as_view(), name="dashboard-applications"),
]
