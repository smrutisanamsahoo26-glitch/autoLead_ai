"""Security API URL routes (/api/v1/security/)."""

from django.urls import path

from audit.views import SecurityEventListView, SecurityPolicyListView

urlpatterns = [
    path("events/", SecurityEventListView.as_view(), name="security-event-list"),
    path("policies/", SecurityPolicyListView.as_view(), name="security-policy-list"),
]
