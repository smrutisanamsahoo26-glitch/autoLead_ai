"""Customers app configuration."""

from django.apps import AppConfig


class CustomersConfig(AppConfig):
    """AppConfig for customers."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "customers"
