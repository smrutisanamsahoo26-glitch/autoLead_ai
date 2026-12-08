"""Inventory REST API views."""

from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSalesManagerOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from config.tenancy import resolve_dealership_for_write
from inventory.models import InventoryVehicle
from inventory.serializers import InventoryVehicleSerializer
from inventory.services import create_vehicle, search_inventory, update_vehicle


class InventoryVehicleViewSet(viewsets.ModelViewSet):
    """Tenant-scoped inventory management and verified vehicle search."""

    serializer_class = InventoryVehicleSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["status", "body_type", "fuel_type", "transmission", "make"]
    search_fields = ["make", "model", "variant", "vin"]
    ordering_fields = ["listed_price", "year", "created_at"]
    ordering = ["-created_at"]

    def get_permissions(self) -> list[BasePermission]:
        if self.action in ("create", "partial_update"):
            return [IsSalesManagerOrAbove(), IsSameDealershipObjectPermission()]
        return [IsSalesAgentOrAbove(), IsSameDealershipObjectPermission()]

    def get_queryset(self) -> QuerySet[InventoryVehicle]:
        return scope_queryset_to_user_dealership(
            InventoryVehicle.objects.select_related("dealership"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: InventoryVehicleSerializer) -> None:
        data = dict(serializer.validated_data)
        requested_dealership_id = data.pop("dealership_id", None)
        dealership = resolve_dealership_for_write(
            self.request.user,  # type: ignore[arg-type]
            requested_dealership_id,
        )
        serializer.instance = create_vehicle(dealership=dealership, data=data)

    def perform_update(self, serializer: InventoryVehicleSerializer) -> None:
        data = dict(serializer.validated_data)
        data.pop("dealership_id", None)
        serializer.instance = update_vehicle(
            vehicle=serializer.instance,  # type: ignore[arg-type]
            data=data,
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Search make, model, variant, or VIN"),
            OpenApiParameter("body_type", str, description="Vehicle body type (e.g. SUV, Sedan)"),
            OpenApiParameter("fuel_type", str, description="Fuel type (petrol, diesel, ev, hybrid)"),
            OpenApiParameter("transmission", str, description="Transmission (automatic, manual)"),
            OpenApiParameter("min_price", str, description="Minimum listed price"),
            OpenApiParameter("max_price", str, description="Maximum listed price"),
            OpenApiParameter("status", str, description="Inventory status (default: available)"),
        ]
    )
    @action(detail=False, methods=["get"], url_path="search")
    def search(self, request: Request) -> Response:
        """Search verified tenant inventory by structured vehicle criteria."""
        qs = search_inventory(queryset=self.get_queryset(), params=request.query_params)
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)
