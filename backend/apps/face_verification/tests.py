import io

import pytest
from django.urls import reverse
from PIL import Image
from rest_framework import status

from apps.face_verification.models import FaceComparison
from conftest import (
    build_synthetic_aadhaar_bytes,
    build_synthetic_live_bytes,
    build_synthetic_pan_bytes,
    to_uploaded_file,
)


@pytest.mark.django_db
def test_face_comparisons_match_mismatch_and_missing_face(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)

    pan_doc_id = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes(face_variant=0))},
        format="multipart",
    ).data["id"]

    aad_doc_id = api_client.post(
        reverse("document-upload"),
        {
            "document_type": "AADHAAR",
            "file": to_uploaded_file("aadhaar.png", build_synthetic_aadhaar_bytes(face_variant=0)),
        },
        format="multipart",
    ).data["id"]

    # 1. PAN vs Aadhaar (same person)
    pa_res = api_client.post(
        reverse("face-pan-aadhaar"),
        {"pan_document_id": pan_doc_id, "aadhaar_document_id": aad_doc_id},
        format="json",
    )
    assert pa_res.status_code == status.HTTP_200_OK
    assert pa_res.data["comparison_status"] == FaceComparison.ComparisonStatus.MATCH
    assert pa_res.data["similarity_score"] >= 70.0
    assert pa_res.data["liveness_status"] == FaceComparison.LivenessStatus.NOT_APPLICABLE

    # 2. PAN vs Live (same person)
    pl_res = api_client.post(
        reverse("face-pan-live"),
        {
            "document_id": pan_doc_id,
            "live_photo": to_uploaded_file("live0.png", build_synthetic_live_bytes(face_variant=0)),
        },
        format="multipart",
    )
    assert pl_res.status_code == status.HTTP_200_OK
    assert pl_res.data["comparison_status"] == FaceComparison.ComparisonStatus.MATCH
    assert pl_res.data["similarity_score"] >= 70.0
    assert pl_res.data["liveness_status"] == FaceComparison.LivenessStatus.NOT_CONFIGURED

    # 3. Aadhaar vs Live (same person)
    al_res = api_client.post(
        reverse("face-aadhaar-live"),
        {
            "document_id": aad_doc_id,
            "live_photo": to_uploaded_file("live0.png", build_synthetic_live_bytes(face_variant=0)),
        },
        format="multipart",
    )
    assert al_res.status_code == status.HTTP_200_OK
    assert al_res.data["comparison_status"] == FaceComparison.ComparisonStatus.MATCH
    assert al_res.data["similarity_score"] >= 70.0
    assert al_res.data["liveness_status"] == FaceComparison.LivenessStatus.NOT_CONFIGURED

    # 4. Different person live photo yields strictly lower score (not MATCH)
    diff_res = api_client.post(
        reverse("face-pan-live"),
        {
            "document_id": pan_doc_id,
            "live_photo": to_uploaded_file("live1.png", build_synthetic_live_bytes(face_variant=1)),
        },
        format="multipart",
    )
    assert diff_res.status_code == status.HTTP_200_OK
    assert diff_res.data["similarity_score"] < pl_res.data["similarity_score"]
    assert diff_res.data["comparison_status"] in {
        FaceComparison.ComparisonStatus.MANUAL_REVIEW,
        FaceComparison.ComparisonStatus.MISMATCH,
    }

    # 5. Live image with no usable face -> FAILED with null score (no fabricated score)
    no_face_img = Image.new("RGB", (300, 300), color=(210, 210, 210))
    buf = io.BytesIO()
    no_face_img.save(buf, format="PNG")
    no_face_res = api_client.post(
        reverse("face-pan-live"),
        {"document_id": pan_doc_id, "live_photo": to_uploaded_file("blank_live.png", buf.getvalue())},
        format="multipart",
    )
    assert no_face_res.status_code == status.HTTP_200_OK
    assert no_face_res.data["comparison_status"] == FaceComparison.ComparisonStatus.FAILED
    assert no_face_res.data["similarity_score"] is None
    assert no_face_res.data["error_details"]
