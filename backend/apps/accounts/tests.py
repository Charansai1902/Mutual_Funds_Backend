import pytest
from django.urls import reverse
from rest_framework import status

from apps.accounts.models import ConsentRecord, User


@pytest.mark.django_db
def test_register_login_refresh_profile_logout(api_client):
    # 1. Registration (even if role='ADMIN' is sent, public registration must force APPLICANT)
    reg_res = api_client.post(
        reverse("auth-register"),
        {
            "username": "newinvestor",
            "email": "investor@example.com",
            "password": "StrongPassword123!",
            "password_confirm": "StrongPassword123!",
            "role": "ADMIN",
            "consent_given": True,
        },
        format="json",
    )
    assert reg_res.status_code == status.HTTP_201_CREATED
    assert reg_res.data["role"] == User.Role.APPLICANT
    assert reg_res.data["kyc_consent_active"] is True

    # 2. Login with username
    login_res = api_client.post(
        reverse("auth-login"),
        {"username": "newinvestor", "password": "StrongPassword123!"},
        format="json",
    )
    assert login_res.status_code == status.HTTP_200_OK
    assert "access" in login_res.data
    assert "refresh" in login_res.data
    assert login_res.data["user"]["username"] == "newinvestor"

    # 3. Login with email
    email_login_res = api_client.post(
        reverse("auth-login"),
        {"username": "investor@example.com", "password": "StrongPassword123!"},
        format="json",
    )
    assert email_login_res.status_code == status.HTTP_200_OK

    # 4. Token refresh
    refresh_res = api_client.post(
        reverse("auth-token-refresh"),
        {"refresh": login_res.data["refresh"]},
        format="json",
    )
    assert refresh_res.status_code == status.HTTP_200_OK
    assert "access" in refresh_res.data

    # 5. Profile requires authentication
    unauth_res = api_client.get(reverse("auth-profile"))
    assert unauth_res.status_code == status.HTTP_401_UNAUTHORIZED

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh_res.data['access']}")
    profile_res = api_client.get(reverse("auth-profile"))
    assert profile_res.status_code == status.HTTP_200_OK
    assert profile_res.data["email"] == "investor@example.com"

    # 6. Consent revocation & re-consent
    revoke_res = api_client.post(
        reverse("auth-consent"),
        {"purpose": ConsentRecord.Purpose.KYC_PROCESSING, "consent_given": False},
        format="json",
    )
    assert revoke_res.status_code == status.HTTP_201_CREATED
    assert revoke_res.data["consent_given"] is False

    # 7. Logout blacklists refresh token
    active_refresh = refresh_res.data.get("refresh", login_res.data["refresh"])
    logout_res = api_client.post(
        reverse("auth-logout"),
        {"refresh": active_refresh},
        format="json",
    )
    assert logout_res.status_code == status.HTTP_200_OK

    reused_res = api_client.post(
        reverse("auth-token-refresh"),
        {"refresh": active_refresh},
        format="json",
    )
    assert reused_res.status_code == status.HTTP_401_UNAUTHORIZED
