"""Authentication, profile, password reset, and admin user-management views."""

import logging

from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.audit import record_audit_event
from accounts.models import User
from accounts.permissions import (
    IsDealershipAdmin,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from accounts.serializers import (
    AdminUserCreateSerializer,
    AdminUserUpdateSerializer,
    CustomTokenObtainPairSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    UserProfileSerializer,
)

logger = logging.getLogger("autolead.auth")


class LoginView(TokenObtainPairView):
    """Issue JWT access and refresh tokens with rate limiting."""

    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_login"


class RefreshTokenView(TokenRefreshView):
    """Rotate and refresh JWT access tokens with rate limiting."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_refresh"


class LogoutView(APIView):
    """Invalidate (blacklist) the user's refresh token."""

    permission_classes = [IsAuthenticated]
    serializer_class = LogoutSerializer

    def post(self, request: Request) -> Response:
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_audit_event(
            action="auth.logout",
            resource_type="User",
            resource_id=str(request.user.id),
            actor_user=request.user,  # type: ignore[arg-type]
        )
        return Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)


class MeView(generics.RetrieveUpdateAPIView):
    """Retrieve or update the authenticated user's profile."""

    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self) -> User:
        return self.request.user  # type: ignore[return-value]


class PasswordResetRequestView(APIView):
    """Initiate password reset without disclosing whether the email exists."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_password_reset"
    serializer_class = PasswordResetRequestSerializer

    def post(self, request: Request) -> Response:
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            record_audit_event(
                action="auth.password_reset_requested",
                resource_type="User",
                resource_id=str(user.id),
                actor_user=user,
            )
            # In production, dispatch email via Celery; never return token in HTTP response.
            logger.info("Password reset token generated for user_id=%s uid_len=%d", user.id, len(uid))
            _ = token

        return Response(
            {"detail": "If an account exists for that email, a password reset link has been issued."},
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    """Confirm password reset with uid, token, and new_password."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_password_reset"
    serializer_class = PasswordResetConfirmSerializer

    def post(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        record_audit_event(
            action="auth.password_reset_confirmed",
            resource_type="User",
            resource_id=str(user.id),
            actor_user=user,
        )
        return Response({"detail": "Password has been reset successfully."}, status=status.HTTP_200_OK)


class AdminUserListCreateView(generics.ListCreateAPIView):
    """List or register users within the administrator's authorized dealership scope."""

    permission_classes = [IsDealershipAdmin]

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            User.objects.select_related("dealership").order_by("created_at"),
            self.request.user,  # type: ignore[arg-type]
        )

    def get_serializer_class(self):  # type: ignore[no-untyped-def]
        if self.request.method == "POST":
            return AdminUserCreateSerializer
        return UserProfileSerializer

    def perform_create(self, serializer: AdminUserCreateSerializer) -> None:
        created_user = serializer.save()
        record_audit_event(
            action="auth.user_created",
            resource_type="User",
            resource_id=str(created_user.id),
            actor_user=self.request.user,  # type: ignore[arg-type]
            dealership_id=created_user.dealership_id,
            metadata={"role": created_user.role},
        )


class AdminUserDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a user within the administrator's authorized dealership scope."""

    permission_classes = [IsDealershipAdmin, IsSameDealershipObjectPermission]
    queryset = User.objects.select_related("dealership").all()

    def get_serializer_class(self):  # type: ignore[no-untyped-def]
        if self.request.method in ("PUT", "PATCH"):
            return AdminUserUpdateSerializer
        return UserProfileSerializer

    def perform_update(self, serializer: AdminUserUpdateSerializer) -> None:
        updated_user = serializer.save()
        record_audit_event(
            action="auth.user_updated",
            resource_type="User",
            resource_id=str(updated_user.id),
            actor_user=self.request.user,  # type: ignore[arg-type]
            dealership_id=updated_user.dealership_id,
            metadata={"role": updated_user.role, "is_active": updated_user.is_active},
        )
