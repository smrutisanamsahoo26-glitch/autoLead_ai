"""Lead and LeadEvent REST API views."""

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from config.tenancy import resolve_dealership_for_write
from leads.models import Lead, LeadEvent
from leads.serializers import LeadEventSerializer, LeadSerializer
from leads.services import create_lead, update_lead


class LeadViewSet(viewsets.ModelViewSet):
    """Tenant-scoped CRUD (list, create, retrieve, partial_update) and event history for leads."""

    serializer_class = LeadSerializer
    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["status", "intent_label", "preferred_body_type", "preferred_fuel_type"]
    search_fields = ["customer__full_name", "customer__phone", "intent_label"]
    ordering_fields = ["buying_intent_score", "created_at", "updated_at"]
    ordering = ["-buying_intent_score", "-created_at"]

    def get_queryset(self) -> QuerySet[Lead]:
        return scope_queryset_to_user_dealership(
            Lead.objects.select_related("dealership", "customer", "conversation", "assigned_to"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: LeadSerializer) -> None:
        data = dict(serializer.validated_data)
        dealership = resolve_dealership_for_write(
            self.request.user,  # type: ignore[arg-type]
            data.pop("dealership_id", None),
        )
        serializer.instance = create_lead(
            dealership=dealership,
            actor_user=self.request.user,  # type: ignore[arg-type]
            data=data,
        )

    def perform_update(self, serializer: LeadSerializer) -> None:
        data = dict(serializer.validated_data)
        data.pop("dealership_id", None)
        data.pop("customer_id", None)
        data.pop("conversation_id", None)
        serializer.instance = update_lead(
            lead=serializer.instance,  # type: ignore[arg-type]
            actor_user=self.request.user,  # type: ignore[arg-type]
            data=data,
        )

    @extend_schema(responses={200: LeadEventSerializer(many=True)})
    @action(detail=True, methods=["get"], url_path="events")
    def events(self, request: Request, pk: str | None = None) -> Response:
        """List chronological lifecycle events for a lead."""
        lead = self.get_object()
        qs = LeadEvent.objects.filter(
            dealership_id=lead.dealership_id,
            lead=lead,
        ).order_by("created_at")
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(LeadEventSerializer(page, many=True).data)
        return Response(LeadEventSerializer(qs, many=True).data)
