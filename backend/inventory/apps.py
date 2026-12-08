"""Inventory app configuration."""

from django.apps import AppConfig


class InventoryConfig(AppConfig):
    """AppConfig for inventory."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "inventory"
