from django.urls import path

from .views import PANNameMatchView

urlpatterns = [
    path("pan/", PANNameMatchView.as_view(), name="name-verify-pan"),
]
