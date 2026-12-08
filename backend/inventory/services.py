"""Business logic services for dealership inventory."""

from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet
from rest_framework.exceptions import ValidationError

from dealerships.models import Dealership
from inventory.models import InventoryVehicle, VehicleStatus


@transaction.atomic
def create_vehicle(*, dealership: Dealership, data: dict[str, Any]) -> InventoryVehicle:
    """Create a verified inventory vehicle enforcing VIN uniqueness per dealership."""
    vin = data["vin"]
    if InventoryVehicle.objects.filter(dealership=dealership, vin=vin).exists():
        raise ValidationError({"vin": "A vehicle with this VIN already exists in this dealership."})
    return InventoryVehicle.objects.create(dealership=dealership, **data)


@transaction.atomic
def update_vehicle(*, vehicle: InventoryVehicle, data: dict[str, Any]) -> InventoryVehicle:
    """Update vehicle details while enforcing VIN uniqueness within the dealership."""
    new_vin = data.get("vin")
    if (
        new_vin
        and new_vin != vehicle.vin
        and InventoryVehicle.objects.filter(dealership_id=vehicle.dealership_id, vin=new_vin)
        .exclude(id=vehicle.id)
        .exists()
    ):
        raise ValidationError({"vin": "A vehicle with this VIN already exists in this dealership."})

    for field, value in data.items():
        setattr(vehicle, field, value)
    vehicle.save()
    return vehicle


def search_inventory(
    *,
    queryset: QuerySet[InventoryVehicle],
    params: dict[str, Any],
) -> QuerySet[InventoryVehicle]:
    """Filter verified inventory by structured vehicle criteria and price range."""
    status_filter = params.get("status") or VehicleStatus.AVAILABLE
    qs = queryset.filter(status=status_filter)

    if body_type := params.get("body_type"):
        qs = qs.filter(body_type__iexact=body_type)
    if fuel_type := params.get("fuel_type"):
        qs = qs.filter(fuel_type__iexact=fuel_type)
    if transmission := params.get("transmission"):
        qs = qs.filter(transmission__iexact=transmission)
    if query := params.get("q"):
        qs = qs.filter(
            Q(make__icontains=query)
            | Q(model__icontains=query)
            | Q(variant__icontains=query)
            | Q(vin__icontains=query)
        )

    for param_name, lookup in (("min_price", "listed_price__gte"), ("max_price", "listed_price__lte")):
        raw_val = params.get(param_name)
        if raw_val not in (None, ""):
            try:
                qs = qs.filter(**{lookup: Decimal(str(raw_val))})
            except (InvalidOperation, ValueError) as exc:
                raise ValidationError({param_name: "Must be a valid decimal number."}) from exc

    return qs.order_by("listed_price", "-year")
