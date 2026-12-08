"""Dealerships app configuration."""

from django.apps import AppConfig


class DealershipsConfig(AppConfig):
    """AppConfig for dealerships."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "dealerships"
