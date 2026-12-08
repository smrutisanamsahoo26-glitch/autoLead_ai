"""Evaluation API URL routes (/api/v1/evaluations/)."""

from django.urls import path

from evaluations.views import (
    EvaluationLeaderboardView,
    EvaluationRunDetailView,
    EvaluationRunListCreateView,
)

urlpatterns = [
    path("runs/", EvaluationRunListCreateView.as_view(), name="evaluation-run-list-create"),
    path("runs/<uuid:pk>/", EvaluationRunDetailView.as_view(), name="evaluation-run-detail"),
    path("leaderboard/", EvaluationLeaderboardView.as_view(), name="evaluation-leaderboard"),
]
