"""REST API views for evaluation runs and model leaderboard."""

import uuid

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserRole
from accounts.permissions import IsAIOperatorOrAdmin, has_roles
from agents.models import PromptVersion
from dealerships.models import Dealership
from evaluations.models import EvaluationDataset, EvaluationRun
from evaluations.serializers import CreateEvaluationRunSerializer, EvaluationRunSerializer
from evaluations.services import get_leaderboard, run_evaluation_experiment

IsEvalViewer = has_roles(
    UserRole.SUPER_ADMIN,
    UserRole.DEALERSHIP_ADMIN,
    UserRole.SALES_MANAGER,
    UserRole.AI_OPERATOR,
)


class EvaluationRunListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/v1/evaluations/runs/"""

    def get_permissions(self):  # type: ignore[no-untyped-def]
        if self.request.method == "POST":
            return [IsAIOperatorOrAdmin()]
        return [IsEvalViewer()]

    def get_queryset(self):  # type: ignore[no-untyped-def]
        user = self.request.user
        qs = EvaluationRun.objects.select_related("dataset", "prompt_version").order_by("-created_at")
        if user.role == UserRole.SUPER_ADMIN:
            return qs
        return qs.filter(Q(dealership_id=user.dealership_id) | Q(dealership__isnull=True))

    def get_serializer_class(self):  # type: ignore[no-untyped-def]
        if self.request.method == "POST":
            return CreateEvaluationRunSerializer
        return EvaluationRunSerializer

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = CreateEvaluationRunSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        dataset = None
        if ds_id := data.get("dataset_id"):
            dataset = EvaluationDataset.objects.filter(id=ds_id).first()
            if dataset is None:
                raise ValidationError({"dataset_id": "EvaluationDataset not found."})

        prompt_ver = None
        if pv_id := data.get("prompt_version_id"):
            prompt_ver = PromptVersion.objects.filter(id=pv_id).first()
            if prompt_ver is None:
                raise ValidationError({"prompt_version_id": "PromptVersion not found."})

        dealership = None
        if request.user.dealership_id:
            dealership = Dealership.objects.filter(id=request.user.dealership_id).first()

        run = run_evaluation_experiment(
            provider=data["provider"],
            model_name=data["model_name"],
            dataset=dataset,
            dealership=dealership,
            prompt_version=prompt_ver,
            parameters=data.get("parameters"),
            is_baseline=data.get("is_baseline", False),
            limit=data.get("limit"),
        )
        return Response(EvaluationRunSerializer(run).data, status=status.HTTP_201_CREATED)


class EvaluationRunDetailView(generics.RetrieveAPIView):
    """GET /api/v1/evaluations/runs/{id}/"""

    permission_classes = [IsEvalViewer]
    serializer_class = EvaluationRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        user = self.request.user
        qs = EvaluationRun.objects.select_related("dataset", "prompt_version")
        if user.role == UserRole.SUPER_ADMIN:
            return qs
        return qs.filter(Q(dealership_id=user.dealership_id) | Q(dealership__isnull=True))


class EvaluationLeaderboardView(APIView):
    """GET /api/v1/evaluations/leaderboard/"""

    permission_classes = [IsEvalViewer]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        raw_ds = request.query_params.get("dataset_id")
        ds_id = None
        if raw_ds:
            try:
                ds_id = uuid.UUID(raw_ds)
            except ValueError as exc:
                raise ValidationError({"dataset_id": "Invalid UUID."}) from exc
        return Response({"results": get_leaderboard(dataset_id=ds_id)})
