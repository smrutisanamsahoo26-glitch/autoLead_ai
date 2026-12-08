"""Shared abstract base models and tenant-scoping helpers."""

import uuid

from django.db import models


class UUIDTimeStampedModel(models.Model):
    """Abstract base model with UUID primary key and timezone-aware timestamps."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantQuerySet(models.QuerySet):
    """QuerySet enforcing explicit dealership-level tenant filtering."""

    def for_dealership(self, dealership_id: uuid.UUID) -> "TenantQuerySet":
        return self.filter(dealership_id=dealership_id)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):  # type: ignore[misc]
    """Default manager providing `.for_dealership()` scoping."""


class TenantScopedModel(UUIDTimeStampedModel):
    """Abstract base model for entities owned by a specific dealership tenant."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantManager()

    class Meta:
        abstract = True
