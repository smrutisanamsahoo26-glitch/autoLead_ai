"""URL routes for AutoLead Agent execution and trace APIs."""

from django.urls import path

from agents.views import (
    AgentRunDetailView,
    AgentRunResumeView,
    AgentRunTraceView,
    RunConversationAgentView,
)

urlpatterns = [
    path(
        "conversations/<uuid:pk>/run/",
        RunConversationAgentView.as_view(),
        name="agent-conversation-run",
    ),
    path("runs/<uuid:pk>/", AgentRunDetailView.as_view(), name="agent-run-detail"),
    path("runs/<uuid:pk>/trace/", AgentRunTraceView.as_view(), name="agent-run-trace"),
    path("runs/<uuid:pk>/resume/", AgentRunResumeView.as_view(), name="agent-run-resume"),
]
