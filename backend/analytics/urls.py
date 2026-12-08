"""Dashboard analytics URL routes."""

from django.urls import path

from analytics.views import (
    DashboardConversionsView,
    DashboardLeadsView,
    DashboardSummaryView,
)

urlpatterns = [
    path("summary/", DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("leads/", DashboardLeadsView.as_view(), name="dashboard-leads"),
    path("conversions/", DashboardConversionsView.as_view(), name="dashboard-conversions"),
]
