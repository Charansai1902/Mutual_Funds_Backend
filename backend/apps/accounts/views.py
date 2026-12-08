from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.audit.services import log_audit_event

from .models import ConsentRecord
from .serializers import (
    ConsentSerializer,
    CustomTokenObtainPairSerializer,
    LogoutSerializer,
    RegisterSerializer,
    UserProfileSerializer,
)
from .services import record_user_consent


@extend_schema(
    tags=["Authentication"],
    summary="Register applicant account",
    description="Register a new applicant user. Public registration always creates an APPLICANT account.",
)
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        consent_given = bool(serializer.validated_data.get("consent_given", False))
        consent_version = serializer.validated_data.get("consent_version", "v1.0")
        user = serializer.save()

        if consent_given:
            record_user_consent(
                user=user,
                purpose=ConsentRecord.Purpose.KYC_PROCESSING,
                consent_given=True,
                consent_version=consent_version,
                request=request,
            )

        log_audit_event(
            action="USER_REGISTERED",
            user=user,
            request=request,
            target_type="User",
            target_id=str(user.id),
            status_code=status.HTTP_201_CREATED,
            metadata={"role": user.role, "consent_given": consent_given},
        )
        return Response(UserProfileSerializer(user).data, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=["Authentication"],
    summary="Login and obtain JWT tokens",
    description="Authenticate using username or email and password to receive JWT access and refresh tokens.",
)
class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            user_data = response.data.get("user", {})
            log_audit_event(
                action="USER_LOGIN_SUCCESS",
                request=request,
                target_type="User",
                target_id=str(user_data.get("id", "")),
                status_code=status.HTTP_200_OK,
                metadata={"username": user_data.get("username", "")},
            )
        return response


@extend_schema(
    tags=["Authentication"],
    summary="Refresh JWT access token",
)
class RefreshTokenView(TokenRefreshView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"


@extend_schema(
    tags=["Authentication"],
    summary="Logout and blacklist refresh token",
    request=LogoutSerializer,
    responses={200: {"type": "object", "properties": {"detail": {"type": "string"}}}},
)
class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:
            return Response({"detail": "Invalid or already blacklisted refresh token."}, status=status.HTTP_400_BAD_REQUEST)

        log_audit_event(
            action="USER_LOGOUT",
            user=request.user,
            request=request,
            target_type="User",
            target_id=str(request.user.id),
            status_code=status.HTTP_200_OK,
        )
        return Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Authentication"],
    summary="Get authenticated user profile",
)
class ProfileView(generics.RetrieveAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


@extend_schema(
    tags=["Authentication"],
    summary="List or record KYC processing consent",
    description="Applicants must record explicit consent before personal documents or biometric images are processed.",
)
class ConsentView(generics.ListCreateAPIView):
    serializer_class = ConsentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ConsentRecord.objects.none()
        return ConsentRecord.objects.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = record_user_consent(
            user=request.user,
            purpose=serializer.validated_data.get("purpose", ConsentRecord.Purpose.KYC_PROCESSING),
            consent_given=serializer.validated_data.get("consent_given", False),
            consent_version=serializer.validated_data.get("consent_version", "v1.0"),
            request=request,
        )
        return Response(ConsentSerializer(record).data, status=status.HTTP_201_CREATED)
