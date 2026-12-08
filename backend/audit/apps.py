"""Audit app configuration."""

from django.apps import AppConfig


class AuditConfig(AppConfig):
    """AppConfig for audit."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "audit"
