"""Celery tasks for monitoring."""

from celery import shared_task


@shared_task(name="monitoring.health_ping")
def health_ping() -> str:
    """Lightweight task used to verify Celery worker execution."""
    return "pong"
