"""Dealership vehicle inventory models."""

from django.db import models

from config.models import TenantScopedModel


class VehicleStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    RESERVED = "reserved", "Reserved"
    SOLD = "sold", "Sold"
    MAINTENANCE = "maintenance", "Maintenance"


class InventoryVehicle(TenantScopedModel):
    """Verified dealership vehicle record used for grounded recommendations."""

    vin = models.CharField(max_length=64)
    make = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    variant = models.CharField(max_length=120, blank=True, default="")
    year = models.PositiveIntegerField()
    body_type = models.CharField(max_length=50, db_index=True)
    fuel_type = models.CharField(max_length=50, db_index=True)
    transmission = models.CharField(max_length=50, db_index=True)
    color = models.CharField(max_length=50, blank=True, default="")
    mileage_km = models.PositiveIntegerField(default=0)
    listed_price = models.DecimalField(max_digits=12, decimal_places=2)
    min_acceptable_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    status = models.CharField(
        max_length=24,
        choices=VehicleStatus.choices,
        default=VehicleStatus.AVAILABLE,
        db_index=True,
    )
    specs = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "inventory_vehicles"
        constraints = [
            models.UniqueConstraint(
                fields=["dealership", "vin"],
                name="uq_inventory_dealership_vin",
            ),
        ]
        indexes = [
            models.Index(
                fields=["dealership", "status", "body_type", "fuel_type", "listed_price"],
                name="idx_inv_search",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.year} {self.make} {self.model} ({self.vin})"
