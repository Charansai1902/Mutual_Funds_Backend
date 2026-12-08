"""Role-based and object-level permissions for the KYC backend."""

from rest_framework.permissions import BasePermission


def is_officer_or_admin(user) -> bool:
    """Return True if the authenticated user is a KYC officer, admin, or superuser."""
    if not user or not user.is_authenticated:
        return False
    return bool(
        user.is_superuser
        or getattr(user, "role", None) in {"KYC_OFFICER", "ADMIN"}
    )


def resolve_owner_user(obj):
    """Resolve the owning User instance from Applicant, KYCDocument, KYCApplication, etc."""
    if obj is None:
        return None
    if hasattr(obj, "user"):
        return obj.user
    if hasattr(obj, "applicant") and hasattr(obj.applicant, "user"):
        return obj.applicant.user
    if hasattr(obj, "kyc_application") and hasattr(obj.kyc_application, "applicant"):
        return obj.kyc_application.applicant.user
    return None


class IsKYCOfficerOrAdmin(BasePermission):
    """Allow access only to KYC Officers and Administrators."""

    message = "Only KYC officers or administrators can perform this action."

    def has_permission(self, request, view):
        return is_officer_or_admin(request.user)


class IsAdminRole(BasePermission):
    """Allow access only to Administrator users."""

    message = "Only administrators can perform this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_superuser or getattr(user, "role", None) == "ADMIN")
        )


class IsOwnerOrKYCOfficerOrAdmin(BasePermission):
    """Allow object access to the owning applicant or a KYC officer / administrator."""

    message = "You do not have permission to access this KYC resource."

    def has_object_permission(self, request, view, obj):
        if is_officer_or_admin(request.user):
            return True
        owner = resolve_owner_user(obj)
        return owner is not None and owner.pk == request.user.pk
