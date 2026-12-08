from rest_framework import serializers

from .models import Applicant


class ApplicantSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=20)
    address = serializers.CharField(required=False, allow_blank=True, max_length=500)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Applicant
        fields = [
            "id",
            "user",
            "username",
            "application_reference",
            "full_name",
            "date_of_birth",
            "contact_email",
            "phone_number",
            "phone_masked",
            "address",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "username",
            "application_reference",
            "phone_masked",
            "created_at",
            "updated_at",
        ]

    def validate_full_name(self, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise serializers.ValidationError("Full name must contain at least 2 characters.")
        return cleaned

    def create(self, validated_data):
        phone_number = validated_data.pop("phone_number", "")
        address = validated_data.pop("address", "")
        applicant = Applicant(**validated_data)
        if phone_number:
            applicant.phone_number = phone_number
        if address:
            applicant.address = address
        applicant.save()
        return applicant

    def update(self, instance, validated_data):
        phone_number = validated_data.pop("phone_number", None)
        address = validated_data.pop("address", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if phone_number is not None:
            instance.phone_number = phone_number
        if address is not None:
            instance.address = address
        instance.save()
        return instance
