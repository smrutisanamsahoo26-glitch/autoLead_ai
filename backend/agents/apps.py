"""Agents app configuration."""

from django.apps import AppConfig


class AgentsConfig(AppConfig):
    """AppConfig for agents."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "agents"
