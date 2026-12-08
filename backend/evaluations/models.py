"""Model evaluation dataset, case, and result models."""

from django.db import models

from config.models import UUIDTimeStampedModel


class EvaluationDataset(UUIDTimeStampedModel):
    """Curated golden dataset for evaluating AI performance."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="evaluation_datasets",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=32)
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "evaluation_datasets"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "version"],
                name="uq_eval_dataset_name_ver",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name}@{self.version}"


class EvaluationCase(UUIDTimeStampedModel):
    """Individual test case in an evaluation dataset."""

    dataset = models.ForeignKey(
        EvaluationDataset,
        on_delete=models.CASCADE,
        related_name="cases",
    )
    language = models.CharField(max_length=16, default="en", db_index=True)
    input_text = models.TextField()
    expected_intent = models.CharField(max_length=64)
    expected_entities = models.JSONField(default=dict, blank=True)
    is_adversarial = models.BooleanField(default=False, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "evaluation_cases"

    def __str__(self) -> str:
        return f"EvalCase {self.id} ({self.language})"


class EvaluationResult(UUIDTimeStampedModel):
    """Scored output for an EvaluationCase run against a model/prompt."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="evaluation_results",
        null=True,
        blank=True,
    )
    dataset = models.ForeignKey(
        EvaluationDataset,
        on_delete=models.CASCADE,
        related_name="results",
    )
    case = models.ForeignKey(
        EvaluationCase,
        on_delete=models.CASCADE,
        related_name="results",
    )
    prompt_version = models.ForeignKey(
        "agents.PromptVersion",
        on_delete=models.SET_NULL,
        related_name="evaluation_results",
        null=True,
        blank=True,
    )
    model_name = models.CharField(max_length=120, db_index=True)
    predicted_intent = models.CharField(max_length=64)
    predicted_entities = models.JSONField(default=dict, blank=True)
    intent_correct = models.BooleanField(default=False)
    entity_score = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    grounding_passed = models.BooleanField(default=True)
    latency_ms = models.PositiveIntegerField(default=0)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "evaluation_results"
        indexes = [
            models.Index(fields=["dataset", "model_name", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"EvalResult {self.model_name} (intent={self.intent_correct})"
