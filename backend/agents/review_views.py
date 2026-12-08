"""REST API views for HumanLoop review queue and approval actions."""

import uuid

from rest_framework import generics, serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSalesManagerOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from agents.models import HumanReview, HumanReviewStatus
from agents.review_services import approve_review, edit_and_approve_review, reject_review
from agents.serializers import HumanReviewSerializer


class ReviewEditSerializer(serializers.Serializer):
    final_response = serializers.CharField(required=True, allow_blank=False)


class ReviewRejectSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    request_regeneration = serializers.BooleanField(required=False, default=False)


class PendingReviewListView(generics.ListAPIView):
    """GET /api/v1/reviews/pending/ — list pending HumanReviews for the dealership."""

    permission_classes = [IsSalesAgentOrAbove]
    serializer_class = HumanReviewSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            HumanReview.objects.filter(status=HumanReviewStatus.PENDING).order_by("created_at"),
            self.request.user,  # type: ignore[arg-type]
        )


class ReviewDetailView(generics.RetrieveAPIView):
    """GET /api/v1/reviews/{id}/ — retrieve a HumanReview record."""

    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    serializer_class = HumanReviewSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            HumanReview.objects.all(),
            self.request.user,  # type: ignore[arg-type]
        )


def _get_scoped_review(request: Request, pk: uuid.UUID) -> HumanReview | None:
    return (
        scope_queryset_to_user_dealership(
            HumanReview.objects.select_related("agent_run", "conversation"),
            request.user,  # type: ignore[arg-type]
        )
        .filter(id=pk)
        .first()
    )


class ReviewApproveView(APIView):
    """POST /api/v1/reviews/{id}/approve/"""

    permission_classes = [IsSalesManagerOrAbove, IsSameDealershipObjectPermission]
    serializer_class = HumanReviewSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        review = _get_scoped_review(request, pk)
        if review is None:
            return Response(
                {"error": {"code": "not_found", "message": "Review not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        updated, wf = approve_review(review=review, reviewer=request.user)  # type: ignore[arg-type]
        data = HumanReviewSerializer(updated).data
        data["workflow_id"] = str(wf.id) if wf else None
        return Response(data, status=status.HTTP_200_OK)


class ReviewEditView(APIView):
    """POST /api/v1/reviews/{id}/edit/"""

    permission_classes = [IsSalesManagerOrAbove, IsSameDealershipObjectPermission]
    serializer_class = ReviewEditSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        review = _get_scoped_review(request, pk)
        if review is None:
            return Response(
                {"error": {"code": "not_found", "message": "Review not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = ReviewEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated, wf = edit_and_approve_review(
            review=review,
            reviewer=request.user,  # type: ignore[arg-type]
            final_response=serializer.validated_data["final_response"],
        )
        data = HumanReviewSerializer(updated).data
        data["workflow_id"] = str(wf.id) if wf else None
        return Response(data, status=status.HTTP_200_OK)


class ReviewRejectView(APIView):
    """POST /api/v1/reviews/{id}/reject/"""

    permission_classes = [IsSalesManagerOrAbove, IsSameDealershipObjectPermission]
    serializer_class = ReviewRejectSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        review = _get_scoped_review(request, pk)
        if review is None:
            return Response(
                {"error": {"code": "not_found", "message": "Review not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = ReviewRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated, wf = reject_review(
            review=review,
            reviewer=request.user,  # type: ignore[arg-type]
            rejection_reason=serializer.validated_data["reason"],
            request_regeneration=serializer.validated_data["request_regeneration"],
        )
        data = HumanReviewSerializer(updated).data
        data["workflow_id"] = str(wf.id) if wf else None
        return Response(data, status=status.HTTP_200_OK)
