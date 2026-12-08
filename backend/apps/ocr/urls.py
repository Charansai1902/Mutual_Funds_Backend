from django.urls import path

from .views import AadhaarOCRView, PANOCRView

urlpatterns = [
    path("pan/", PANOCRView.as_view(), name="ocr-pan"),
    path("aadhaar/", AadhaarOCRView.as_view(), name="ocr-aadhaar"),
]
