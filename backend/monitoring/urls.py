"""Monitoring URL routes."""

from django.urls import path

from monitoring.views import HealthCheckView, ReadinessCheckView

urlpatterns = [
    path("", HealthCheckView.as_view(), name="health-liveness"),
    path("ready/", ReadinessCheckView.as_view(), name="health-readiness"),
]
