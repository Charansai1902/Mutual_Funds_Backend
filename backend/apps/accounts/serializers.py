from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import ConsentRecord, User
from .services import has_active_kyc_consent


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})
    password_confirm = serializers.CharField(write_only=True, style={"input_type": "password"})
    consent_given = serializers.BooleanField(write_only=True, required=False, default=False)
    consent_version = serializers.CharField(write_only=True, required=False, default="v1.0")

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "password",
            "password_confirm",
            "consent_given",
            "consent_version",
            "role",
            "created_at",
        ]
        read_only_fields = ["id", "role", "created_at"]

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        validate_password(attrs["password"])
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        validated_data.pop("consent_given", None)
        validated_data.pop("consent_version", None)
        # Public registration always assigns APPLICANT role to prevent privilege escalation.
        return User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=validated_data["password"],
            role=User.Role.APPLICANT,
        )


class UserProfileSerializer(serializers.ModelSerializer):
    kyc_consent_active = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "role", "is_active", "kyc_consent_active", "created_at"]
        read_only_fields = fields

    def get_kyc_consent_active(self, obj) -> bool:
        return has_active_kyc_consent(obj)


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Supports login via username or email and returns basic user metadata."""

    def validate(self, attrs):
        username_or_email = attrs.get(self.username_field, "")
        password = attrs.get("password", "")
        user = authenticate(request=self.context.get("request"), username=username_or_email, password=password)
        if user is None and "@" in username_or_email:
            matched = User.objects.filter(email__iexact=username_or_email).first()
            if matched:
                attrs[self.username_field] = matched.username
        data = super().validate(attrs)
        data["user"] = UserProfileSerializer(self.user).data
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(help_text="JWT refresh token to blacklist.")


class ConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ["id", "purpose", "consent_given", "consent_version", "consented_at", "revoked_at"]
        read_only_fields = ["id", "consented_at", "revoked_at"]
