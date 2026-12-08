"""Customer REST API views."""

from django.db.models import QuerySet
from rest_framework import viewsets

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from config.tenancy import resolve_dealership_for_write
from customers.models import Customer
from customers.serializers import CustomerSerializer
from customers.services import create_customer, update_customer


class CustomerViewSet(viewsets.ModelViewSet):
    """Tenant-scoped CRUD (list, create, retrieve, partial_update) for customers."""

    serializer_class = CustomerSerializer
    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["preferred_language", "city"]
    search_fields = ["full_name", "phone", "email"]
    ordering_fields = ["created_at", "full_name"]
    ordering = ["-created_at"]

    def get_queryset(self) -> QuerySet[Customer]:
        return scope_queryset_to_user_dealership(
            Customer.objects.select_related("dealership"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: CustomerSerializer) -> None:
        data = dict(serializer.validated_data)
        requested_dealership_id = data.pop("dealership_id", None)
        dealership = resolve_dealership_for_write(
            self.request.user,  # type: ignore[arg-type]
            requested_dealership_id,
        )
        serializer.instance = create_customer(dealership=dealership, data=data)

    def perform_update(self, serializer: CustomerSerializer) -> None:
        data = dict(serializer.validated_data)
        data.pop("dealership_id", None)
        serializer.instance = update_customer(
            customer=serializer.instance,  # type: ignore[arg-type]
            data=data,
        )
