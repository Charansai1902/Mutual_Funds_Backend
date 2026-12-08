import io

import pytest
from django.urls import reverse
from PIL import Image
from rest_framework import status

from apps.documents.models import KYCDocument
from conftest import build_synthetic_aadhaar_bytes, build_synthetic_pan_bytes, to_uploaded_file


@pytest.mark.django_db
def test_pan_and_aadhaar_ocr_extraction_and_masking(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)

    pan_upload = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes())},
        format="multipart",
    )
    pan_id = pan_upload.data["id"]

    pan_ocr = api_client.post(reverse("ocr-pan"), {"document_id": pan_id}, format="json")
    assert pan_ocr.status_code == status.HTTP_200_OK
    assert pan_ocr.data["ocr_status"] == KYCDocument.OCRStatus.COMPLETED
    assert "Aarav Kumar Sharma" in pan_ocr.data["extracted_fields"]["display_name"]
    assert pan_ocr.data["extracted_fields"]["masked_pan"] == "AB******4F"
    # Full raw PAN must not be returned
    assert "ABCDE1234F" not in str(pan_ocr.data)

    aad_upload = api_client.post(
        reverse("document-upload"),
        {"document_type": "AADHAAR", "file": to_uploaded_file("aadhaar.png", build_synthetic_aadhaar_bytes())},
        format="multipart",
    )
    aad_id = aad_upload.data["id"]

    aad_ocr = api_client.post(reverse("ocr-aadhaar"), {"document_id": aad_id}, format="json")
    assert aad_ocr.status_code == status.HTTP_200_OK
    assert aad_ocr.data["ocr_status"] == KYCDocument.OCRStatus.COMPLETED
    assert aad_ocr.data["extracted_fields"]["masked_aadhaar"] == "XXXX-XXXX-1098"
    # Full 12-digit Aadhaar must NEVER be persisted or returned
    assert "9876 5432 1098" not in str(aad_ocr.data)
    assert "987654321098" not in str(aad_ocr.data)


@pytest.mark.django_db
def test_ocr_error_and_unavailable_handling(api_client, applicant_user, applicant_profile, settings):
    api_client.force_authenticate(user=applicant_user)

    # Blank white image -> OCR should fail gracefully (no fabricated text)
    blank = Image.new("RGB", (600, 400), color=(255, 255, 255))
    buf = io.BytesIO()
    blank.save(buf, format="PNG")
    blank_upload = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("blank.png", buf.getvalue())},
        format="multipart",
    )
    blank_id = blank_upload.data["id"]

    fail_res = api_client.post(reverse("ocr-pan"), {"document_id": blank_id}, format="json")
    assert fail_res.status_code == status.HTTP_200_OK
    assert fail_res.data["ocr_status"] == KYCDocument.OCRStatus.FAILED
    assert fail_res.data["error"]

    # Wrong document type on PAN OCR endpoint
    aad_upload = api_client.post(
        reverse("document-upload"),
        {"document_type": "AADHAAR", "file": to_uploaded_file("aadhaar.png", build_synthetic_aadhaar_bytes())},
        format="multipart",
    )
    wrong_type_res = api_client.post(reverse("ocr-pan"), {"document_id": aad_upload.data["id"]}, format="json")
    assert wrong_type_res.status_code == status.HTTP_400_BAD_REQUEST

    # Unavailable OCR provider -> explicit 503 + UNAVAILABLE status
    settings.KYC_OCR_PROVIDER = "nonexistent_ocr"
    unavail_res = api_client.post(reverse("ocr-pan"), {"document_id": blank_id}, format="json")
    assert unavail_res.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert unavail_res.data["ocr_status"] == KYCDocument.OCRStatus.UNAVAILABLE
