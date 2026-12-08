"""Conversation and message models."""

from django.conf import settings
from django.db import models

from config.models import TenantScopedModel


class ConversationChannel(models.TextChoices):
    WEB = "web", "Web Chat"
    WHATSAPP = "whatsapp", "WhatsApp"
    SMS = "sms", "SMS"
    WALK_IN = "walk_in", "Walk-In"


class ConversationMode(models.TextChoices):
    AI_ACTIVE = "ai_active", "AI Active"
    PENDING_APPROVAL = "pending_approval", "Pending Approval"
    HUMAN_HANDOVER = "human_handover", "Human Handover"
    CLOSED = "closed", "Closed"


class Conversation(TenantScopedModel):
    """Customer conversation thread scoped to a dealership."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="conversations",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="assigned_conversations",
        null=True,
        blank=True,
    )
    channel = models.CharField(
        max_length=24,
        choices=ConversationChannel.choices,
        default=ConversationChannel.WEB,
    )
    mode = models.CharField(
        max_length=24,
        choices=ConversationMode.choices,
        default=ConversationMode.AI_ACTIVE,
        db_index=True,
    )
    detected_language = models.CharField(max_length=16, default="en")
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "conversations"
        indexes = [
            models.Index(
                fields=["dealership", "mode", "-last_message_at"],
                name="idx_conv_inbox",
            ),
        ]

    def __str__(self) -> str:
        return f"Conversation {self.id} ({self.mode})"


class MessageSenderType(models.TextChoices):
    CUSTOMER = "customer", "Customer"
    AI = "ai", "AI Assistant"
    SALESPERSON = "salesperson", "Salesperson"
    SYSTEM = "system", "System"


class MessageStatus(models.TextChoices):
    RECEIVED = "received", "Received"
    PROCESSED = "processed", "Processed"
    PENDING_APPROVAL = "pending_approval", "Pending Approval"
    SENT = "sent", "Sent"
    BLOCKED = "blocked", "Blocked"
    FAILED = "failed", "Failed"


class Message(TenantScopedModel):
    """Individual message within a conversation, with idempotency key."""

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender_type = models.CharField(
        max_length=24,
        choices=MessageSenderType.choices,
        db_index=True,
    )
    sender_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="sent_messages",
        null=True,
        blank=True,
    )
    idempotency_key = models.CharField(max_length=128)
    content = models.TextField()
    status = models.CharField(
        max_length=24,
        choices=MessageStatus.choices,
        default=MessageStatus.RECEIVED,
        db_index=True,
    )
    ai_processed_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "messages"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "idempotency_key"],
                name="uq_message_conv_idempotency",
            ),
        ]
        indexes = [
            models.Index(
                fields=["dealership", "conversation", "created_at"],
                name="idx_msg_history",
            ),
        ]

    def __str__(self) -> str:
        return f"Message {self.id} ({self.sender_type})"
