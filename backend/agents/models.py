"""AI orchestration, model call, prompt version, and human review models."""

from django.conf import settings
from django.db import models

from config.models import UUIDTimeStampedModel


class PromptVersion(UUIDTimeStampedModel):
    """Versioned prompt and model policy for reproducible AI executions."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="prompt_versions",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=32)
    system_prompt = models.TextField()
    model_policy = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "prompt_versions"
        constraints = [
            models.UniqueConstraint(
                fields=["dealership", "name", "version"],
                name="uq_prompt_dealership_name_ver",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name}@{self.version}"


class AgentRunStatus(models.TextChoices):
    RUNNING = "running", "Running"
    WAITING_APPROVAL = "waiting_approval", "Waiting Approval"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    FALLBACK = "fallback", "Fallback"
    BLOCKED = "blocked", "Blocked"


class AgentRun(UUIDTimeStampedModel):
    """Single LangGraph workflow execution record."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="agent_runs",
    )
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        related_name="agent_runs",
    )
    trigger_message = models.ForeignKey(
        "conversations.Message",
        on_delete=models.SET_NULL,
        related_name="triggered_agent_runs",
        null=True,
        blank=True,
    )
    prompt_version = models.ForeignKey(
        PromptVersion,
        on_delete=models.SET_NULL,
        related_name="agent_runs",
        null=True,
        blank=True,
    )
    workflow_name = models.CharField(max_length=100, default="autolead_agent")
    trace_id = models.CharField(max_length=64, db_index=True)
    status = models.CharField(
        max_length=24,
        choices=AgentRunStatus.choices,
        default=AgentRunStatus.RUNNING,
        db_index=True,
    )
    requires_human_review = models.BooleanField(default=False, db_index=True)
    total_latency_ms = models.PositiveIntegerField(default=0)
    input_state = models.JSONField(default=dict, blank=True)
    output_state = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, default="")

    class Meta:
        db_table = "agent_runs"
        indexes = [
            models.Index(fields=["dealership", "trace_id"]),
            models.Index(fields=["dealership", "status", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"AgentRun {self.id} ({self.status})"


class ModelCallStatus(models.TextChoices):
    SUCCESS = "success", "Success"
    ERROR = "error", "Error"
    TIMEOUT = "timeout", "Timeout"
    FALLBACK = "fallback", "Fallback"


class ModelCall(UUIDTimeStampedModel):
    """Individual LLM provider call within an AgentRun."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="model_calls",
    )
    agent_run = models.ForeignKey(
        AgentRun,
        on_delete=models.CASCADE,
        related_name="model_calls",
    )
    prompt_version = models.ForeignKey(
        PromptVersion,
        on_delete=models.SET_NULL,
        related_name="model_calls",
        null=True,
        blank=True,
    )
    task_type = models.CharField(max_length=64, db_index=True)
    provider = models.CharField(max_length=64)
    model_name = models.CharField(max_length=120)
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    estimated_cost_usd = models.DecimalField(
        max_digits=10, decimal_places=6, default=0
    )
    latency_ms = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=24,
        choices=ModelCallStatus.choices,
        default=ModelCallStatus.SUCCESS,
        db_index=True,
    )
    request_metadata = models.JSONField(default=dict, blank=True)
    response_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "model_calls"
        indexes = [
            models.Index(fields=["dealership", "provider", "model_name"]),
        ]

    def __str__(self) -> str:
        return f"ModelCall {self.provider}/{self.model_name} ({self.status})"


class HumanReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    EDITED_APPROVED = "edited_approved", "Edited & Approved"
    REJECTED = "rejected", "Rejected"
    REGENERATION_REQUESTED = "regeneration_requested", "Regeneration Requested"


class HumanReview(UUIDTimeStampedModel):
    """HumanLoop approval record for sensitive AI-drafted responses."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="human_reviews",
    )
    agent_run = models.ForeignKey(
        AgentRun,
        on_delete=models.CASCADE,
        related_name="human_reviews",
    )
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        related_name="human_reviews",
    )
    message = models.ForeignKey(
        "conversations.Message",
        on_delete=models.SET_NULL,
        related_name="human_reviews",
        null=True,
        blank=True,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="completed_reviews",
        null=True,
        blank=True,
    )
    reason = models.CharField(max_length=255)
    drafted_response = models.TextField()
    final_response = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=24,
        choices=HumanReviewStatus.choices,
        default=HumanReviewStatus.PENDING,
        db_index=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "human_reviews"
        indexes = [
            models.Index(fields=["dealership", "status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"HumanReview {self.id} ({self.status})"


class LangGraphCheckpoint(models.Model):
    """Durable PostgreSQL checkpoint storage for LangGraph stateful workflows."""

    thread_id = models.CharField(max_length=128, db_index=True)
    checkpoint_ns = models.CharField(max_length=128, default="")
    checkpoint_id = models.CharField(max_length=128)
    parent_checkpoint_id = models.CharField(max_length=128, null=True, blank=True)
    checkpoint_type = models.CharField(max_length=64)
    checkpoint_data = models.BinaryField()
    metadata_type = models.CharField(max_length=64, default="msgpack")
    metadata_data = models.BinaryField(default=b"")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "langgraph_checkpoints"
        constraints = [
            models.UniqueConstraint(
                fields=["thread_id", "checkpoint_ns", "checkpoint_id"],
                name="uq_lg_checkpoint_thread_ns_id",
            ),
        ]
        indexes = [
            models.Index(fields=["thread_id", "checkpoint_ns", "-created_at"]),
        ]


class LangGraphCheckpointWrite(models.Model):
    """Durable PostgreSQL intermediate channel writes for LangGraph checkpoints."""

    thread_id = models.CharField(max_length=128, db_index=True)
    checkpoint_ns = models.CharField(max_length=128, default="")
    checkpoint_id = models.CharField(max_length=128)
    task_id = models.CharField(max_length=128)
    idx = models.IntegerField()
    channel = models.CharField(max_length=128)
    value_type = models.CharField(max_length=64)
    value_data = models.BinaryField()

    class Meta:
        db_table = "langgraph_checkpoint_writes"
        constraints = [
            models.UniqueConstraint(
                fields=["thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"],
                name="uq_lg_write_key",
            ),
        ]


class WorkflowStatus(models.TextChoices):
    QUEUED = "QUEUED", "Queued"
    RUNNING = "RUNNING", "Running"
    WAITING_FOR_HUMAN = "WAITING_FOR_HUMAN", "Waiting For Human"
    RETRYING = "RETRYING", "Retrying"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"
    CANCELLED = "CANCELLED", "Cancelled"


class WorkflowExecution(UUIDTimeStampedModel):
    """Persistent async workflow execution record tracking Celery + LangGraph lifecycle."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="workflow_executions",
    )
    task_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    workflow_type = models.CharField(max_length=64, db_index=True)
    idempotency_key = models.CharField(max_length=128)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.SET_NULL,
        related_name="workflow_executions",
        null=True,
        blank=True,
    )
    agent_run = models.ForeignKey(
        AgentRun,
        on_delete=models.SET_NULL,
        related_name="workflow_executions",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=24,
        choices=WorkflowStatus.choices,
        default=WorkflowStatus.QUEUED,
        db_index=True,
    )
    current_node = models.CharField(max_length=64, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    max_retries = models.PositiveIntegerField(default=3)
    error_type = models.CharField(max_length=120, blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    execution_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "workflow_executions"
        constraints = [
            models.UniqueConstraint(
                fields=["dealership", "workflow_type", "idempotency_key"],
                name="uq_workflow_dealership_type_idempotency",
            ),
        ]
        indexes = [
            models.Index(fields=["dealership", "status", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"WorkflowExecution {self.id} ({self.workflow_type}: {self.status})"


class OutboxStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    PUBLISHED = "PUBLISHED", "Published"
    FAILED = "FAILED", "Failed"


class OutboxEvent(UUIDTimeStampedModel):
    """Transactional outbox event ensuring reliable publication to Celery after DB commit."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="outbox_events",
        null=True,
        blank=True,
    )
    event_type = models.CharField(max_length=64, db_index=True)
    aggregate_type = models.CharField(max_length=64)
    aggregate_id = models.CharField(max_length=64, db_index=True)
    idempotency_key = models.CharField(max_length=128, unique=True)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=OutboxStatus.choices,
        default=OutboxStatus.PENDING,
        db_index=True,
    )
    attempts = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "outbox_events"
        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]


class DeadLetterJob(UUIDTimeStampedModel):
    """Dead-letter record for poison or permanently failed async workflow tasks."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="dead_letter_jobs",
        null=True,
        blank=True,
    )
    workflow = models.ForeignKey(
        WorkflowExecution,
        on_delete=models.SET_NULL,
        related_name="dead_letter_jobs",
        null=True,
        blank=True,
    )
    task_name = models.CharField(max_length=128, db_index=True)
    task_id = models.CharField(max_length=128, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    error_type = models.CharField(max_length=120)
    error_message = models.TextField()
    retry_count = models.PositiveIntegerField(default=0)
    resolved = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "dead_letter_jobs"
        indexes = [
            models.Index(fields=["dealership", "resolved", "-created_at"]),
        ]
