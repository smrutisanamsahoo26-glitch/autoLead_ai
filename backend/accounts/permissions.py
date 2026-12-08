"""Role-based and object-level tenant isolation permissions."""

from typing import Any

from django.db.models import QuerySet
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from accounts.models import User, UserRole
from dealerships.models import Dealership


def has_roles(*allowed_roles: str) -> type[BasePermission]:
    """Return a DRF permission class allowing only authenticated users with one of allowed_roles."""

    class RolePermission(BasePermission):
        def has_permission(self, request: Request, view: APIView) -> bool:
            user = request.user
            return bool(
                user
                and user.is_authenticated
                and user.is_active
                and getattr(user, "role", None) in allowed_roles
            )

    RolePermission.__name__ = f"HasRole_{'_'.join(allowed_roles)}"
    return RolePermission


IsSuperAdmin = has_roles(UserRole.SUPER_ADMIN)
IsDealershipAdmin = has_roles(UserRole.SUPER_ADMIN, UserRole.DEALERSHIP_ADMIN)
IsSalesManagerOrAbove = has_roles(
    UserRole.SUPER_ADMIN, UserRole.DEALERSHIP_ADMIN, UserRole.SALES_MANAGER
)
IsSalesAgentOrAbove = has_roles(
    UserRole.SUPER_ADMIN,
    UserRole.DEALERSHIP_ADMIN,
    UserRole.SALES_MANAGER,
    UserRole.SALES_AGENT,
)
IsAIOperatorOrAdmin = has_roles(
    UserRole.SUPER_ADMIN, UserRole.DEALERSHIP_ADMIN, UserRole.AI_OPERATOR
)


class IsSameDealershipObjectPermission(BasePermission):
    """Enforce object-level dealership isolation (SUPER_ADMIN bypasses)."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        if user.role == UserRole.SUPER_ADMIN:
            return True
        if user.dealership_id is None:
            return False
        if isinstance(obj, Dealership):
            return obj.id == user.dealership_id
        obj_dealership_id = getattr(obj, "dealership_id", None)
        return obj_dealership_id is not None and obj_dealership_id == user.dealership_id


def scope_queryset_to_user_dealership(queryset: QuerySet[Any], user: User) -> QuerySet[Any]:
    """Filter a tenant-scoped queryset to the authenticated user's dealership."""
    if not (user and user.is_authenticated and user.is_active):
        return queryset.none()
    if user.role == UserRole.SUPER_ADMIN:
        return queryset
    if user.dealership_id is None:
        return queryset.none()
    return queryset.filter(dealership_id=user.dealership_id)
