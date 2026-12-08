"""Security and operational audit log models."""

from django.conf import settings
from django.db import models

from config.models import UUIDTimeStampedModel


class AuditLog(UUIDTimeStampedModel):
    """Immutable audit trail for security events, approvals, and administrative actions."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=100, db_index=True)
    resource_type = models.CharField(max_length=64, db_index=True)
    resource_id = models.CharField(max_length=64, blank=True, default="")
    trace_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dealership", "action", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"AuditLog {self.action} ({self.resource_type})"


class SecuritySeverity(models.TextChoices):
    LOW = "LOW", "Low"
    MEDIUM = "MEDIUM", "Medium"
    HIGH = "HIGH", "High"
    CRITICAL = "CRITICAL", "Critical"


class SecurityEvent(UUIDTimeStampedModel):
    """Recorded AI security or guardrail incident (with PII redacted)."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="security_events",
        null=True,
        blank=True,
    )
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.SET_NULL,
        related_name="security_events",
        null=True,
        blank=True,
    )
    agent_run = models.ForeignKey(
        "agents.AgentRun",
        on_delete=models.SET_NULL,
        related_name="security_events",
        null=True,
        blank=True,
    )
    event_type = models.CharField(max_length=64, db_index=True)
    severity = models.CharField(
        max_length=16,
        choices=SecuritySeverity.choices,
        default=SecuritySeverity.MEDIUM,
        db_index=True,
    )
    risk_score = models.DecimalField(max_digits=4, decimal_places=3, default=0)
    blocked = models.BooleanField(default=False, db_index=True)
    redacted_excerpt = models.TextField(blank=True, default="")
    matched_rules = models.JSONField(default=list, blank=True)
    trace_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "security_events"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dealership", "severity", "-created_at"]),
        ]


class SecurityPolicy(UUIDTimeStampedModel):
    """Configurable tenant or platform-wide AutoGuard security policy."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="security_policies",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=120)
    max_input_length = models.PositiveIntegerField(default=4000)
    max_model_calls_per_run = models.PositiveIntegerField(default=8)
    block_on_injection = models.BooleanField(default=True)
    mask_pii_in_logs = models.BooleanField(default=True)
    require_human_approval_for_discounts = models.BooleanField(default=True)
    require_grounding_validation = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "security_policies"
        ordering = ["name"]


class AIGovernanceRecord(UUIDTimeStampedModel):
    """End-to-end governance record linking model, prompt version, validation, and human sign-off."""

    dealership = models.ForeignKey(
        "dealerships.Dealership",
        on_delete=models.CASCADE,
        related_name="governance_records",
    )
    agent_run = models.ForeignKey(
        "agents.AgentRun",
        on_delete=models.CASCADE,
        related_name="governance_records",
    )
    model_provider = models.CharField(max_length=64, blank=True, default="")
    model_name = models.CharField(max_length=120, blank=True, default="")
    prompt_version = models.CharField(max_length=64, blank=True, default="v1.0.0")
    ai_decision = models.JSONField(default=dict, blank=True)
    validation_result = models.JSONField(default=dict, blank=True)
    human_intervention = models.BooleanField(default=False, db_index=True)
    final_action = models.CharField(max_length=64)
    audit_event_ids = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "ai_governance_records"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dealership", "-created_at"]),
        ]
