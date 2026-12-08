"""Serializers for evaluation runs and leaderboard APIs."""

from rest_framework import serializers

from evaluations.models import EvaluationRun


class CreateEvaluationRunSerializer(serializers.Serializer):
    """Input serializer to trigger a reproducible EvaluationRun."""

    dataset_id = serializers.UUIDField(required=False, allow_null=True)
    provider = serializers.CharField(max_length=64, default="fake")
    model_name = serializers.CharField(max_length=120, default="fake-deterministic-v1")
    prompt_version_id = serializers.UUIDField(required=False, allow_null=True)
    parameters = serializers.DictField(required=False, default=dict)
    is_baseline = serializers.BooleanField(required=False, default=False)
    limit = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=500)


class EvaluationRunSerializer(serializers.ModelSerializer):
    dataset_name = serializers.CharField(source="dataset.name", read_only=True)
    dataset_version = serializers.CharField(source="dataset.version", read_only=True)

    class Meta:
        model = EvaluationRun
        fields = (
            "id",
            "dealership",
            "dataset",
            "dataset_name",
            "dataset_version",
            "prompt_version",
            "provider",
            "model_name",
            "parameters",
            "status",
            "is_baseline",
            "regression_detected",
            "regression_details",
            "metrics",
            "total_cases",
            "passed_cases",
            "started_at",
            "completed_at",
            "created_at",
        )
        read_only_fields = fields
