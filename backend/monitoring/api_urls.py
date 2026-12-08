"""Monitoring API URL routes (/api/v1/monitoring/)."""

from django.urls import path

from monitoring.views import (
    MonitoringAgentRunsView,
    MonitoringModelsView,
    MonitoringOverviewView,
    MonitoringWorkersView,
    PrometheusMetricsView,
)

urlpatterns = [
    path("metrics/", PrometheusMetricsView.as_view(), name="prometheus-metrics"),
    path("overview/", MonitoringOverviewView.as_view(), name="monitoring-overview"),
    path("models/", MonitoringModelsView.as_view(), name="monitoring-models"),
    path("workers/", MonitoringWorkersView.as_view(), name="monitoring-workers"),
    path("agent-runs/", MonitoringAgentRunsView.as_view(), name="monitoring-agent-runs"),
]
