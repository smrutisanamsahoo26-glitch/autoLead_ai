"""API v1 URL routing."""

from django.urls import include, path

urlpatterns = [
    path("health/", include("monitoring.urls")),
    path("auth/", include("accounts.urls")),
]
