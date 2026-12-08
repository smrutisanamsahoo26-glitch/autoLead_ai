"""Monitoring app configuration."""

from django.apps import AppConfig


class MonitoringConfig(AppConfig):
    """AppConfig for monitoring."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "monitoring"
