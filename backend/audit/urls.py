"""Audit API URL routes (/api/v1/audit/)."""

from django.urls import path

from audit.views import AuditLogListView

urlpatterns = [
    path("logs/", AuditLogListView.as_view(), name="audit-log-list"),
]
