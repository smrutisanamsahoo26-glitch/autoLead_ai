"""URL routes for asynchronous workflow management (/api/v1/workflows/)."""

from django.urls import path

from agents.views import WorkflowCancelView, WorkflowDetailView, WorkflowListCreateView

urlpatterns = [
    path("", WorkflowListCreateView.as_view(), name="workflow-list-create"),
    path("<uuid:pk>/", WorkflowDetailView.as_view(), name="workflow-detail"),
    path("<uuid:pk>/cancel/", WorkflowCancelView.as_view(), name="workflow-cancel"),
]
