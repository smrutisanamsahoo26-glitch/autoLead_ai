"""DealerCopilot URL routes (/api/v1/copilot/)."""

from django.urls import path

from analytics.copilot_views import CopilotHistoryView, CopilotQueryView

urlpatterns = [
    path("query/", CopilotQueryView.as_view(), name="copilot-query"),
    path("history/", CopilotHistoryView.as_view(), name="copilot-history"),
]
