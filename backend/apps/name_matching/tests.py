import pytest
from django.urls import reverse
from rest_framework import status

from apps.name_matching.models import NameComparison
from conftest import build_synthetic_pan_bytes, to_uploaded_file


@pytest.mark.django_db
def test_entered_name_vs_pan_name_matching(api_client, applicant_user, applicant_profile):
    api_client.force_authenticate(user=applicant_user)

    pan_doc_id = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes())},
        format="multipart",
    ).data["id"]

    # 1. Exact normalized match (handles casing, punctuation, honorifics, spacing)
    exact_res = api_client.post(
        reverse("name-verify-pan"),
        {"entered_name": "  Mr. aarav   kumar, sharma ", "pan_document_id": pan_doc_id},
        format="json",
    )
    assert exact_res.status_code == status.HTTP_200_OK
    assert exact_res.data["match_status"] == NameComparison.MatchStatus.MATCH
    assert exact_res.data["similarity_score"] == 100.0
    assert exact_res.data["match_details"]["auto_kyc_approved"] is False

    # 2. Initials match -> routes to MANUAL_REVIEW rather than blind approval
    init_res = api_client.post(
        reverse("name-verify-pan"),
        {"entered_name": "A K Sharma", "pan_document_id": pan_doc_id},
        format="json",
    )
    assert init_res.status_code == status.HTTP_200_OK
    assert init_res.data["match_status"] == NameComparison.MatchStatus.MANUAL_REVIEW
    assert init_res.data["similarity_score"] is not None

    # 3. Complete mismatch
    mismatch_res = api_client.post(
        reverse("name-verify-pan"),
        {"entered_name": "Priya Nair", "pan_document_id": pan_doc_id},
        format="json",
    )
    assert mismatch_res.status_code == status.HTTP_200_OK
    assert mismatch_res.data["match_status"] == NameComparison.MatchStatus.MISMATCH
    assert mismatch_res.data["similarity_score"] < 65.0
