from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import ConsentRecord
from apps.documents.document_service import purge_expired_documents
from apps.documents.models import KYCDocument
from conftest import build_synthetic_aadhaar_bytes, build_synthetic_pan_bytes, to_uploaded_file


@pytest.mark.django_db
def test_pan_and_aadhaar_upload_encryption_and_delete(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)

    # PAN upload
    pan_bytes = build_synthetic_pan_bytes()
    pan_res = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", pan_bytes)},
        format="multipart",
    )
    assert pan_res.status_code == status.HTTP_201_CREATED
    assert pan_res.data["document_type"] == "PAN"
    assert pan_res.data["is_encrypted"] is True

    # Stored file on disk must be encrypted (not raw PNG header)
    doc = KYCDocument.objects.get(pk=pan_res.data["id"])
    with doc.file.open("rb") as fh:
        stored_bytes = fh.read()
    assert not stored_bytes.startswith(b"\x89PNG")

    # Aadhaar upload
    aadhaar_bytes = build_synthetic_aadhaar_bytes()
    aad_res = api_client.post(
        reverse("document-upload"),
        {"document_type": "AADHAAR", "file": to_uploaded_file("aadhaar.png", aadhaar_bytes)},
        format="multipart",
    )
    assert aad_res.status_code == status.HTTP_201_CREATED
    assert aad_res.data["document_type"] == "AADHAAR"

    # Delete / purge document
    del_res = api_client.delete(reverse("document-detail", kwargs={"pk": doc.id}))
    assert del_res.status_code == status.HTTP_204_NO_CONTENT
    doc.refresh_from_db()
    assert doc.is_deleted is True
    assert doc.verification_status == KYCDocument.VerificationStatus.PURGED


@pytest.mark.django_db
def test_invalid_document_and_missing_consent_rejection(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)

    # Invalid document_type
    bad_type = api_client.post(
        reverse("document-upload"),
        {"document_type": "PASSPORT", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes())},
        format="multipart",
    )
    assert bad_type.status_code == status.HTTP_400_BAD_REQUEST

    # Non-image payload pretending to be PNG
    fake_png = SimpleUploadedFile("fake.png", b"not-a-real-image-payload", content_type="image/png")
    bad_file = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": fake_png},
        format="multipart",
    )
    assert bad_file.status_code == status.HTTP_400_BAD_REQUEST

    # Revoke consent -> upload must be blocked
    ConsentRecord.objects.filter(user=applicant_user).update(consent_given=False, revoked_at=timezone.now())
    no_consent = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes())},
        format="multipart",
    )
    assert no_consent.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_retention_policy_purge(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)
    res = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes())},
        format="multipart",
    )
    assert res.status_code == status.HTTP_201_CREATED
    doc = KYCDocument.objects.get(pk=res.data["id"])
    doc.retention_expires_at = timezone.now() - timedelta(days=1)
    doc.save(update_fields=["retention_expires_at"])

    purged = purge_expired_documents()
    assert purged == 1
    doc.refresh_from_db()
    assert doc.is_deleted is True
