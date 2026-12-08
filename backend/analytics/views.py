"""Dashboard analytics REST API views."""

import uuid

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User, UserRole
from accounts.permissions import IsSalesAgentOrAbove
from analytics.services import (
    get_dashboard_conversions,
    get_dashboard_leads,
    get_dashboard_summary,
)


def _resolve_read_dealership_id(request: Request) -> uuid.UUID:
    user: User = request.user  # type: ignore[assignment]
    raw_param = request.query_params.get("dealership_id")
    if user.role == UserRole.SUPER_ADMIN:
        if raw_param:
            try:
                return uuid.UUID(raw_param)
            except ValueError as exc:
                raise ValidationError({"dealership_id": "Invalid UUID."}) from exc
        if user.dealership_id:
            return user.dealership_id
        raise ValidationError({"dealership_id": "dealership_id query param is required."})

    if user.dealership_id is None:
        raise PermissionDenied("Authenticated user has no assigned dealership.")
    if raw_param and str(user.dealership_id) != raw_param:
        raise PermissionDenied("Cannot view analytics for another dealership.")
    return user.dealership_id


class DashboardSummaryView(APIView):
    """GET /api/v1/dashboard/summary/"""

    permission_classes = [IsSalesAgentOrAbove]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        dealership_id = _resolve_read_dealership_id(request)
        return Response(get_dashboard_summary(dealership_id))


class DashboardLeadsView(APIView):
    """GET /api/v1/dashboard/leads/"""

    permission_classes = [IsSalesAgentOrAbove]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        dealership_id = _resolve_read_dealership_id(request)
        return Response(get_dashboard_leads(dealership_id))


class DashboardConversionsView(APIView):
    """GET /api/v1/dashboard/conversions/"""

    permission_classes = [IsSalesAgentOrAbove]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        dealership_id = _resolve_read_dealership_id(request)
        return Response(get_dashboard_conversions(dealership_id))
