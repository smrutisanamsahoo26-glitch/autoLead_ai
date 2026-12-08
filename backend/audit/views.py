"""REST API views for AutoGuard security events, policies, and audit logs."""

from django.db.models import Q
from rest_framework import generics

from accounts.models import UserRole
from accounts.permissions import has_roles, scope_queryset_to_user_dealership
from audit.models import AuditLog, SecurityEvent, SecurityPolicy
from audit.serializers import (
    AuditLogSerializer,
    SecurityEventSerializer,
    SecurityPolicySerializer,
)

IsSecurityViewer = has_roles(
    UserRole.SUPER_ADMIN,
    UserRole.DEALERSHIP_ADMIN,
    UserRole.SALES_MANAGER,
    UserRole.AI_OPERATOR,
)


class SecurityEventListView(generics.ListAPIView):
    """GET /api/v1/security/events/ — tenant-scoped AutoGuard security events."""

    permission_classes = [IsSecurityViewer]
    serializer_class = SecurityEventSerializer
    filterset_fields = ["severity", "blocked", "event_type"]
    ordering_fields = ["created_at", "risk_score"]
    ordering = ["-created_at"]

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            SecurityEvent.objects.all(),
            self.request.user,  # type: ignore[arg-type]
        )


class SecurityPolicyListView(generics.ListAPIView):
    """GET /api/v1/security/policies/ — tenant-scoped and platform-default security policies."""

    permission_classes = [IsSecurityViewer]
    serializer_class = SecurityPolicySerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        user = self.request.user
        if user.role == UserRole.SUPER_ADMIN:
            return SecurityPolicy.objects.filter(is_active=True)
        if user.dealership_id is None:
            return SecurityPolicy.objects.none()
        return SecurityPolicy.objects.filter(
            is_active=True
        ).filter(Q(dealership_id=user.dealership_id) | Q(dealership__isnull=True))


class AuditLogListView(generics.ListAPIView):
    """GET /api/v1/audit/logs/ — tenant-scoped immutable audit logs."""

    permission_classes = [IsSecurityViewer]
    serializer_class = AuditLogSerializer
    filterset_fields = ["action", "resource_type"]
    ordering = ["-created_at"]

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            AuditLog.objects.all(),
            self.request.user,  # type: ignore[arg-type]
        )
