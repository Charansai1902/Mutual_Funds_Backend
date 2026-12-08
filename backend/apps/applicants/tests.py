import pytest
from django.urls import reverse
from rest_framework import status

from apps.applicants.models import Applicant


@pytest.mark.django_db
def test_applicant_crud_and_permissions(api_client, applicant_user, second_applicant_user, officer_user):
    # Unauthenticated blocked
    assert api_client.get(reverse("applicant-me")).status_code == status.HTTP_401_UNAUTHORIZED

    # Create applicant profile
    api_client.force_authenticate(user=applicant_user)
    create_res = api_client.post(
        reverse("applicant-list-create"),
        {
            "full_name": "Aarav Kumar Sharma",
            "date_of_birth": "1994-08-15",
            "contact_email": "aarav@example.com",
            "phone_number": "9876543210",
            "address": "12 Indiranagar, Bengaluru",
        },
        format="json",
    )
    assert create_res.status_code == status.HTTP_201_CREATED
    applicant_id = create_res.data["id"]
    assert create_res.data["application_reference"].startswith("APP-")
    assert create_res.data["phone_masked"] == "******3210"

    # Stored DB fields are encrypted (not plaintext)
    db_applicant = Applicant.objects.get(pk=applicant_id)
    assert "9876543210" not in db_applicant.phone_encrypted
    assert "Indiranagar" not in db_applicant.address_encrypted

    # Retrieve /me/ and PATCH
    me_res = api_client.get(reverse("applicant-me"))
    assert me_res.status_code == status.HTTP_200_OK
    assert me_res.data["id"] == applicant_id

    patch_res = api_client.patch(
        reverse("applicant-detail", kwargs={"pk": applicant_id}),
        {"full_name": "Aarav K Sharma"},
        format="json",
    )
    assert patch_res.status_code == status.HTTP_200_OK
    assert patch_res.data["full_name"] == "Aarav K Sharma"

    # Second applicant cannot access first applicant's detail
    api_client.force_authenticate(user=second_applicant_user)
    forbidden_res = api_client.get(reverse("applicant-detail", kwargs={"pk": applicant_id}))
    assert forbidden_res.status_code == status.HTTP_403_FORBIDDEN

    # Officer can view applicant detail
    api_client.force_authenticate(user=officer_user)
    officer_res = api_client.get(reverse("applicant-detail", kwargs={"pk": applicant_id}))
    assert officer_res.status_code == status.HTTP_200_OK
