"""Dealership tenant models."""

from django.db import models

from config.models import UUIDTimeStampedModel


class Dealership(UUIDTimeStampedModel):
    """Represents a tenant automobile dealership."""

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=120, unique=True)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=120, blank=True, default="")
    currency = models.CharField(max_length=10, default="INR")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    settings = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "dealerships"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.city})"
