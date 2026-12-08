"""API v1 URL routing."""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("health/", include("monitoring.urls")),
    path("auth/", include("accounts.urls")),
    path("customers/", include("customers.urls")),
    path("conversations/", include("conversations.urls")),
    path("leads/", include("leads.urls")),
    path("inventory/", include("inventory.urls")),
    path("dashboard/", include("analytics.urls")),
    path("agents/", include("agents.urls")),
    path("reviews/", include("agents.review_urls")),
    path("workflows/", include("agents.workflow_urls")),
    path("security/", include("audit.security_urls")),
    path("audit/", include("audit.urls")),
    path("evaluations/", include("evaluations.urls")),
    path("monitoring/", include("monitoring.api_urls")),
    path("copilot/", include("analytics.copilot_urls")),
    path("schema/", SpectacularAPIView.as_view(), name="openapi-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="openapi-schema"), name="swagger-ui"),
]
