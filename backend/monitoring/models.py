"""Notification and monitoring models."""

from django.conf import settings
from django.db import models

from config.models import TenantScopedModel


class NotificationType(models.TextChoices):
    HUMAN_REVIEW_REQUIRED = "human_review_required", "Human Review Required"
    HANDOVER_ASSIGNED = "handover_assigned", "Handover Assigned"
    FOLLOW_UP_DUE = "follow_up_due", "Follow-Up Due"
    SECURITY_ALERT = "security_alert", "Security Alert"


class Notification(TenantScopedModel):
    """In-app notification for dealership staff."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(
        max_length=32,
        choices=NotificationType.choices,
        db_index=True,
    )
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True, default="")
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["dealership", "recipient", "is_read", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"Notification({self.notification_type}) -> {self.recipient_id}"
