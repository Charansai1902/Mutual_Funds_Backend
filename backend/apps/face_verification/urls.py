from django.urls import path

from .views import AadhaarVsLiveFaceView, PanVsAadhaarFaceView, PanVsLiveFaceView

urlpatterns = [
    path("pan-aadhaar/", PanVsAadhaarFaceView.as_view(), name="face-pan-aadhaar"),
    path("pan-live/", PanVsLiveFaceView.as_view(), name="face-pan-live"),
    path("aadhaar-live/", AadhaarVsLiveFaceView.as_view(), name="face-aadhaar-live"),
]
