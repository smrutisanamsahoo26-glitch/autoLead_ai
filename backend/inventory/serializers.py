"""Serializers for InventoryVehicle API."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from inventory.models import InventoryVehicle


class InventoryVehicleSerializer(serializers.ModelSerializer):
    """Serializer for verified dealership inventory vehicles."""

    dealership_id = serializers.UUIDField(required=False, write_only=True)

    class Meta:
        model = InventoryVehicle
        fields = (
            "id",
            "dealership",
            "dealership_id",
            "vin",
            "make",
            "model",
            "variant",
            "year",
            "body_type",
            "fuel_type",
            "transmission",
            "color",
            "mileage_km",
            "listed_price",
            "min_acceptable_price",
            "status",
            "specs",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "dealership", "created_at", "updated_at")

    def validate_listed_price(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("listed_price must be greater than zero.")
        return value

    def validate_year(self, value: int) -> int:
        if value < 1990 or value > 2030:
            raise serializers.ValidationError("year must be between 1990 and 2030.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        listed_price = attrs.get("listed_price", getattr(self.instance, "listed_price", None))
        min_price = attrs.get(
            "min_acceptable_price", getattr(self.instance, "min_acceptable_price", None)
        )
        if listed_price is not None and min_price is not None and min_price > listed_price:
            raise serializers.ValidationError(
                {"min_acceptable_price": "min_acceptable_price cannot exceed listed_price."}
            )
        return attrs
