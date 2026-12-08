"""Lead, lead event, and follow-up models."""

from django.conf import settings
from django.db import models

from config.models import TenantScopedModel


class LeadStatus(models.TextChoices):
    NEW = "new", "New"
    QUALIFIED = "qualified", "Qualified"
    TEST_DRIVE_SCHEDULED = "test_drive_scheduled", "Test Drive Scheduled"
    NEGOTIATION = "negotiation", "Negotiation"
    WON = "won", "Won"
    LOST = "lost", "Lost"


class Lead(TenantScopedModel):
    """Structured buying lead extracted and updated from customer conversations."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="leads",
    )
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.SET_NULL,
        related_name="leads",
        null=True,
        blank=True,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_leads",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=32,
        choices=LeadStatus.choices,
        default=LeadStatus.NEW,
        db_index=True,
    )
    intent_label = models.CharField(max_length=64, blank=True, default="")
    buying_intent_score = models.DecimalField(
        max_digits=4, decimal_places=3, default=0
    )
    budget_min = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    budget_max = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    preferred_body_type = models.CharField(max_length=50, blank=True, default="")
    preferred_fuel_type = models.CharField(max_length=50, blank=True, default="")
    preferred_transmission = models.CharField(max_length=50, blank=True, default="")
    preferred_models = models.JSONField(default=list, blank=True)
    timeline = models.CharField(max_length=64, blank=True, default="")
    requirements_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "leads"
        indexes = [
            models.Index(
                fields=["dealership", "status", "-buying_intent_score"],
                name="idx_lead_funnel",
            ),
        ]

    def __str__(self) -> str:
        return f"Lead {self.id} ({self.status})"


class LeadEventType(models.TextChoices):
    CREATED = "created", "Created"
    INTENT_UPDATED = "intent_updated", "Intent Updated"
    STAGE_CHANGED = "stage_changed", "Stage Changed"
    ASSIGNED = "assigned", "Assigned"
    HUMAN_REVIEW = "human_review", "Human Review"
    FOLLOW_UP_SCHEDULED = "follow_up_scheduled", "Follow-Up Scheduled"


class LeadEvent(TenantScopedModel):
    """Immutable audit trail of state changes on a lead."""

    lead = models.ForeignKey(
        Lead,
        on_delete=models.CASCADE,
        related_name="events",
    )
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="lead_events",
        null=True,
        blank=True,
    )
    event_type = models.CharField(
        max_length=32,
        choices=LeadEventType.choices,
        db_index=True,
    )
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "lead_events"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["dealership", "lead", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"LeadEvent {self.event_type} on {self.lead_id}"


class FollowUpStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    MISSED = "missed", "Missed"


class FollowUp(TenantScopedModel):
    """Scheduled salesperson or automated follow-up for a lead."""

    lead = models.ForeignKey(
        Lead,
        on_delete=models.CASCADE,
        related_name="follow_ups",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="follow_ups",
        null=True,
        blank=True,
    )
    channel = models.CharField(max_length=24, default="web")
    scheduled_for = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=24,
        choices=FollowUpStatus.choices,
        default=FollowUpStatus.PENDING,
        db_index=True,
    )
    notes = models.TextField(blank=True, default="")
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "follow_ups"
        ordering = ["scheduled_for"]
        indexes = [
            models.Index(fields=["dealership", "status", "scheduled_for"]),
        ]

    def __str__(self) -> str:
        return f"FollowUp {self.id} ({self.status})"
