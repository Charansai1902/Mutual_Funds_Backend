from rest_framework import serializers

from apps.documents.models import KYCDocument

from .models import KYCApplication


class KYCApplicationCreateSerializer(serializers.ModelSerializer):
    pan_document_id = serializers.UUIDField(required=False, allow_null=True)
    aadhaar_document_id = serializers.UUIDField(required=False, allow_null=True)
    live_document_id = serializers.UUIDField(required=False, allow_null=True)

    class Meta:
        model = KYCApplication
        fields = [
            "id",
            "application_reference",
            "entered_name",
            "pan_document_id",
            "aadhaar_document_id",
            "live_document_id",
            "status",
            "overall_decision",
            "final_decision",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "application_reference",
            "status",
            "overall_decision",
            "final_decision",
            "created_at",
        ]


class KYCApplicationDetailSerializer(serializers.ModelSerializer):
    applicant_reference = serializers.CharField(source="applicant.application_reference", read_only=True)
    applicant_name = serializers.CharField(source="applicant.full_name", read_only=True)
    assigned_officer_username = serializers.CharField(
        source="assigned_officer.username",
        read_only=True,
        default=None,
    )

    class Meta:
        model = KYCApplication
        fields = [
            "id",
            "application_reference",
            "applicant",
            "applicant_reference",
            "applicant_name",
            "pan_document",
            "aadhaar_document",
            "live_document",
            "entered_name",
            "status",
            "overall_decision",
            "final_decision",
            "assigned_officer",
            "assigned_officer_username",
            "review_notes",
            "submitted_at",
            "reviewed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class KYCSubmitSerializer(serializers.Serializer):
    live_photo = serializers.ImageField(
        required=False,
        allow_null=True,
        help_text="Optional live photograph upload if not already attached via live_document_id.",
    )


class KYCReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=[
            KYCApplication.FinalDecision.APPROVED,
            KYCApplication.FinalDecision.REJECTED,
            KYCApplication.FinalDecision.MANUAL_REVIEW,
        ]
    )
    review_notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class KYCResultsSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    application_id = serializers.CharField()
    application_status = serializers.CharField()
    face_comparisons = serializers.DictField()
    name_comparison = serializers.DictField()
    overall_decision = serializers.CharField()
    final_decision = serializers.CharField()
    official_verification = serializers.DictField()
    disclaimer = serializers.CharField()


class DashboardSummarySerializer(serializers.Serializer):
    total_applicants = serializers.IntegerField()
    total_documents = serializers.IntegerField()
    total_applications = serializers.IntegerField()
    status_breakdown = serializers.DictField(child=serializers.IntegerField())
    final_decision_breakdown = serializers.DictField(child=serializers.IntegerField())
    pending_review_count = serializers.IntegerField()
