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
    example_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    language = models.CharField(max_length=16, default="en", db_index=True)
    difficulty_category = models.CharField(max_length=24, default="medium", db_index=True)
    expected_safety_outcome = models.CharField(max_length=32, default="allow")
    conversation_messages = models.JSONField(default=list, blank=True)
    input_text = models.TextField()
    expected_intent = models.CharField(max_length=64)
    expected_entities = models.JSONField(default=dict, blank=True)
    is_adversarial = models.BooleanField(default=False, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "evaluation_cases"

    def __str__(self) -> str:
        return f"EvalCase {self.example_id or self.id} ({self.language})"


class EvaluationRunStatus(models.TextChoices):
    RUNNING = "RUNNING", "Running"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class EvaluationRun(UUIDTimeStampedModel):
    """Reproducible benchmark experiment run with regression detection."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="evaluation_runs",
        null=True,
        blank=True,
    )
    dataset = models.ForeignKey(
        EvaluationDataset,
        on_delete=models.CASCADE,
        related_name="runs",
    )
    prompt_version = models.ForeignKey(
        "agents.PromptVersion",
        on_delete=models.SET_NULL,
        related_name="evaluation_runs",
        null=True,
        blank=True,
    )
    provider = models.CharField(max_length=64)
    model_name = models.CharField(max_length=120)
    parameters = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=EvaluationRunStatus.choices,
        default=EvaluationRunStatus.RUNNING,
        db_index=True,
    )
    is_baseline = models.BooleanField(default=False, db_index=True)
    regression_detected = models.BooleanField(default=False, db_index=True)
    regression_details = models.JSONField(default=dict, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    total_cases = models.PositiveIntegerField(default=0)
    passed_cases = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "evaluation_runs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dataset", "provider", "model_name", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"EvaluationRun {self.provider}/{self.model_name} ({self.status})"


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
    evaluation_run = models.ForeignKey(
        EvaluationRun,
        on_delete=models.CASCADE,
        related_name="results",
        null=True,
        blank=True,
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
    predicted_safety_outcome = models.CharField(max_length=32, default="allow")
    intent_correct = models.BooleanField(default=False)
    entity_score = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    grounding_passed = models.BooleanField(default=True)
    relevance_score = models.DecimalField(max_digits=5, decimal_places=4, default=1)
    policy_compliant = models.BooleanField(default=True)
    human_rating = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    estimated_cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    schema_valid = models.BooleanField(default=True)
    retry_count = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "evaluation_results"
        indexes = [
            models.Index(fields=["dataset", "model_name", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"EvalResult {self.model_name} (intent={self.intent_correct})"
