import pytest
from django.urls import reverse
from rest_framework import status

from apps.audit.models import AuditLog
from apps.kyc.models import KYCApplication
from conftest import (
    build_synthetic_aadhaar_bytes,
    build_synthetic_live_bytes,
    build_synthetic_pan_bytes,
    to_uploaded_file,
)


@pytest.mark.django_db
def test_end_to_end_kyc_workflow_permissions_audit_and_docs(
    api_client,
    applicant_user,
    second_applicant_user,
    applicant_profile,
    officer_user,
):
    api_client.force_authenticate(user=applicant_user)

    pan_id = api_client.post(
        reverse("document-upload"),
        {"document_type": "PAN", "file": to_uploaded_file("pan.png", build_synthetic_pan_bytes(face_variant=0))},
        format="multipart",
    ).data["id"]

    aadhaar_id = api_client.post(
        reverse("document-upload"),
        {
            "document_type": "AADHAAR",
            "file": to_uploaded_file("aadhaar.png", build_synthetic_aadhaar_bytes(face_variant=0)),
        },
        format="multipart",
    ).data["id"]

    live_id = api_client.post(
        reverse("document-upload"),
        {
            "document_type": "LIVE_PHOTO",
            "file": to_uploaded_file("live.png", build_synthetic_live_bytes(face_variant=0)),
        },
        format="multipart",
    ).data["id"]

    # 1. Create KYC Application
    create_res = api_client.post(
        reverse("kyc-application-list-create"),
        {
            "pan_document_id": pan_id,
            "aadhaar_document_id": aadhaar_id,
            "live_document_id": live_id,
            "entered_name": "Aarav Kumar Sharma",
        },
        format="json",
    )
    assert create_res.status_code == status.HTTP_201_CREATED
    app_id = create_res.data["id"]
    app_ref = create_res.data["application_reference"]
    assert app_ref.startswith("KYC-")

    # 2. Submit KYC Application (runs OCR + 3 face comparisons + name matching)
    submit_res = api_client.post(reverse("kyc-application-submit", kwargs={"pk": app_id}), {}, format="json")
    assert submit_res.status_code == status.HTTP_200_OK
    assert submit_res.data["application_id"] == app_ref
    assert submit_res.data["application_status"] == KYCApplication.Status.UNDER_REVIEW
    assert submit_res.data["overall_decision"] == KYCApplication.OverallDecision.RECOMMENDED_REVIEW
    assert submit_res.data["final_decision"] == KYCApplication.FinalDecision.PENDING
    assert submit_res.data["official_verification"]["status"] == "NOT_CONFIGURED"

    # Validate standardized results endpoint response structure
    results_res = api_client.get(reverse("kyc-application-results", kwargs={"pk": app_id}))
    assert results_res.status_code == status.HTTP_200_OK
    for key in ("pan_vs_aadhaar", "pan_vs_live", "aadhaar_vs_live"):
        comp = results_res.data["face_comparisons"][key]
        assert comp["status"] == "MATCH"
        assert 0.0 <= comp["score"] <= 100.0
    assert results_res.data["face_comparisons"]["pan_vs_live"]["liveness_status"] == "NOT_CONFIGURED"
    assert results_res.data["name_comparison"]["status"] == "MATCH"
    assert results_res.data["name_comparison"]["similarity_score"] == 100.0

    # 3. Role-based permissions: applicant cannot review, view dashboard, or view audit logs
    assert (
        api_client.post(
            reverse("kyc-application-review", kwargs={"pk": app_id}),
            {"decision": "APPROVED"},
            format="json",
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert api_client.get(reverse("dashboard-summary")).status_code == status.HTTP_403_FORBIDDEN
    assert api_client.get(reverse("dashboard-applications")).status_code == status.HTTP_403_FORBIDDEN
    assert api_client.get(reverse("audit-log-list")).status_code == status.HTTP_403_FORBIDDEN

    # Second applicant cannot view first applicant's KYC results
    api_client.force_authenticate(user=second_applicant_user)
    assert (
        api_client.get(reverse("kyc-application-results", kwargs={"pk": app_id})).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # 4. Officer review, dashboard, and audit logs
    api_client.force_authenticate(user=officer_user)
    review_res = api_client.post(
        reverse("kyc-application-review", kwargs={"pk": app_id}),
        {"decision": "APPROVED", "review_notes": "All synthetic verification checks verified by officer."},
        format="json",
    )
    assert review_res.status_code == status.HTTP_200_OK
    assert review_res.data["status"] == KYCApplication.Status.APPROVED
    assert review_res.data["final_decision"] == KYCApplication.FinalDecision.APPROVED

    summary_res = api_client.get(reverse("dashboard-summary"))
    assert summary_res.status_code == status.HTTP_200_OK
    assert summary_res.data["total_applications"] == 1
    assert summary_res.data["status_breakdown"]["APPROVED"] == 1

    audit_res = api_client.get(reverse("audit-log-list"), {"application_reference": app_ref})
    assert audit_res.status_code == status.HTTP_200_OK
    actions = {row["action"] for row in audit_res.data["results"]}
    assert {"KYC_APPLICATION_CREATED", "KYC_APPLICATION_SUBMITTED", "KYC_APPLICATION_REVIEWED"} <= actions
    # Verify no sensitive Aadhaar or PAN leaked into audit metadata
    all_logs_text = str(list(AuditLog.objects.values_list("metadata", flat=True)))
    assert "9876 5432 1098" not in all_logs_text
    assert "ABCDE1234F" not in all_logs_text

    # 5. OpenAPI / Swagger / ReDoc endpoints
    api_client.force_authenticate(user=None)
    assert api_client.get(reverse("schema")).status_code == status.HTTP_200_OK
    assert api_client.get(reverse("swagger-ui")).status_code == status.HTTP_200_OK
    assert api_client.get(reverse("redoc")).status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_django_admin_registered_models(client):
    from apps.accounts.models import User

    superuser = User.objects.create_superuser(
        username="superadmin",
        email="superadmin@example.com",
        password="SuperPassword123!",
        role=User.Role.ADMIN,
    )
    client.force_login(superuser)
    for url in (
        "/admin/accounts/user/",
        "/admin/applicants/applicant/",
        "/admin/documents/kycdocument/",
        "/admin/kyc/kycapplication/",
        "/admin/face_verification/facecomparison/",
        "/admin/name_matching/namecomparison/",
        "/admin/audit/auditlog/",
    ):
        res = client.get(url)
        assert res.status_code == status.HTTP_200_OK

