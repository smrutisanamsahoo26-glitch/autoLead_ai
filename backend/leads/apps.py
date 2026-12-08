"""Leads app configuration."""

from django.apps import AppConfig


class LeadsConfig(AppConfig):
    """AppConfig for leads."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "leads"
