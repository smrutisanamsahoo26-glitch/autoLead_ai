"""Celery application configuration for AutoLead AI."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("autolead_ai")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
