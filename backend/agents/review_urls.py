"""URL routes for HumanLoop reviews (/api/v1/reviews/)."""

from django.urls import path

from agents.review_views import (
    PendingReviewListView,
    ReviewApproveView,
    ReviewDetailView,
    ReviewEditView,
    ReviewRejectView,
)

urlpatterns = [
    path("pending/", PendingReviewListView.as_view(), name="review-pending-list"),
    path("<uuid:pk>/", ReviewDetailView.as_view(), name="review-detail"),
    path("<uuid:pk>/approve/", ReviewApproveView.as_view(), name="review-approve"),
    path("<uuid:pk>/edit/", ReviewEditView.as_view(), name="review-edit"),
    path("<uuid:pk>/reject/", ReviewRejectView.as_view(), name="review-reject"),
]
