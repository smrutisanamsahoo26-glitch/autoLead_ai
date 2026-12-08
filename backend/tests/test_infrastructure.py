"""Tests for Django infrastructure, Celery, logging, and exception handling."""

from django.apps import apps
from django.conf import settings
from rest_framework.exceptions import ValidationError

from config.celery import app as celery_app
from config.exceptions import centralized_exception_handler
from config.logging import redact_sensitive_text


def test_postgresql_engine_configured() -> None:
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_all_eleven_apps_registered() -> None:
    installed = {cfg.name for cfg in apps.get_app_configs()}
    expected = {
        "accounts",
        "dealerships",
        "customers",
        "conversations",
        "leads",
        "inventory",
        "agents",
        "evaluations",
        "monitoring",
        "analytics",
        "audit",
    }
    assert expected.issubset(installed)


def test_celery_app_configured_and_task_registered() -> None:
    celery_app.loader.import_default_modules()
    assert "monitoring.health_ping" in celery_app.tasks


def test_structured_logging_redacts_pii_and_secrets() -> None:
    raw = (
        "Lead john.doe@example.com phone +919876543210 "
        "used sk-test-1234567890abcdef and Bearer mySecretJwtToken123"
    )
    redacted = redact_sensitive_text(raw)
    assert "john.doe@example.com" not in redacted
    assert "9876543210" not in redacted
    assert "sk-test-1234567890abcdef" not in redacted
    assert "mySecretJwtToken123" not in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_PHONE]" in redacted
    assert "[REDACTED_SECRET]" in redacted


def test_centralized_exception_handler_formats_errors() -> None:
    exc = ValidationError({"field": ["This field is required."]})
    response = centralized_exception_handler(exc, {"view": None})
    assert response.status_code == 400
    assert "error" in response.data
    assert response.data["error"]["code"] == "invalid"
    assert "trace_id" in response.data["error"]
