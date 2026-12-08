"""Analytics app configuration."""

from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    """AppConfig for analytics."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "analytics"
