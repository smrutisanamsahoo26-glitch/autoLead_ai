"""Serializers for JWT authentication, user profile, registration, and password reset."""

from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from accounts.audit import record_audit_event
from accounts.models import User, UserRole
from dealerships.models import Dealership


class DealershipMembershipSerializer(serializers.ModelSerializer):
    """Safe dealership summary for user profile responses."""

    class Meta:
        model = Dealership
        fields = ("id", "name", "slug", "city", "currency")
        read_only_fields = fields


class UserProfileSerializer(serializers.ModelSerializer):
    """Authenticated user profile with dealership membership."""

    dealership = DealershipMembershipSerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "role",
            "dealership",
            "is_active",
            "created_at",
        )
        read_only_fields = ("id", "email", "role", "dealership", "is_active", "created_at")


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT login serializer embedding role & dealership claims and auditing login attempts."""

    @classmethod
    def get_token(cls, user: User) -> Any:
        token = super().get_token(user)
        token["role"] = user.role
        token["dealership_id"] = str(user.dealership_id) if user.dealership_id else None
        return token

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs.get(self.username_field, "")
        try:
            data = super().validate(attrs)
        except AuthenticationFailed:
            record_audit_event(
                action="auth.login_failed",
                resource_type="User",
                metadata={"email": email},
            )
            raise

        user: User = self.user  # type: ignore[assignment]
        record_audit_event(
            action="auth.login_succeeded",
            resource_type="User",
            resource_id=str(user.id),
            actor_user=user,
        )
        data["user"] = UserProfileSerializer(user).data
        return data


class LogoutSerializer(serializers.Serializer):
    """Validates and blacklists a refresh token on logout."""

    refresh = serializers.CharField(required=True)

    def validate_refresh(self, value: str) -> str:
        try:
            self._token = RefreshToken(value)
        except TokenError as exc:
            raise serializers.ValidationError("Invalid or expired refresh token.") from exc
        return value

    def save(self, **kwargs: Any) -> None:
        self._token.blacklist()


class PasswordResetRequestSerializer(serializers.Serializer):
    """Accepts an email to initiate password reset without leaking account existence."""

    email = serializers.EmailField(required=True)


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Validates uid, reset token, and new password strength."""

    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, write_only=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        try:
            user_id = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist) as exc:
            raise serializers.ValidationError("Invalid password reset link.") from exc

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError("Invalid or expired password reset token.")

        validate_password(attrs["new_password"], user=user)
        attrs["user"] = user
        return attrs

    def save(self, **kwargs: Any) -> User:
        user: User = self.validated_data["user"]
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password", "updated_at"])
        return user


class AdminUserCreateSerializer(serializers.ModelSerializer):
    """Controlled user registration by SUPER_ADMIN or DEALERSHIP_ADMIN."""

    password = serializers.CharField(write_only=True, required=True)
    dealership_id = serializers.UUIDField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = ("id", "email", "full_name", "role", "dealership_id", "password", "is_active")
        read_only_fields = ("id",)

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        request = self.context["request"]
        actor: User = request.user
        requested_role = attrs.get("role", UserRole.SALES_AGENT)
        requested_dealership_id = attrs.pop("dealership_id", None)

        if actor.role == UserRole.DEALERSHIP_ADMIN:
            if requested_role == UserRole.SUPER_ADMIN:
                raise PermissionDenied("Dealership admins cannot create SUPER_ADMIN users.")
            if actor.dealership_id is None:
                raise PermissionDenied("Dealership admin has no assigned dealership.")
            if (
                requested_dealership_id is not None
                and requested_dealership_id != actor.dealership_id
            ):
                raise PermissionDenied("Cannot register users for another dealership.")
            attrs["dealership_id"] = actor.dealership_id
        elif actor.role == UserRole.SUPER_ADMIN:
            if requested_role != UserRole.SUPER_ADMIN and requested_dealership_id is None:
                raise serializers.ValidationError(
                    {"dealership_id": "dealership_id is required for dealership-scoped roles."}
                )
            if requested_dealership_id is not None:
                if not Dealership.objects.filter(id=requested_dealership_id).exists():
                    raise serializers.ValidationError({"dealership_id": "Dealership not found."})
                attrs["dealership_id"] = requested_dealership_id

        return attrs

    def create(self, validated_data: dict[str, Any]) -> User:
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, **validated_data)


class AdminUserUpdateSerializer(serializers.ModelSerializer):
    """Controlled user update by SUPER_ADMIN or DEALERSHIP_ADMIN."""

    class Meta:
        model = User
        fields = ("id", "email", "full_name", "role", "dealership_id", "is_active")
        read_only_fields = ("id", "email", "dealership_id")

    def validate_role(self, value: str) -> str:
        actor: User = self.context["request"].user
        if actor.role != UserRole.SUPER_ADMIN and value == UserRole.SUPER_ADMIN:
            raise PermissionDenied("Only SUPER_ADMIN can assign SUPER_ADMIN role.")
        return value
