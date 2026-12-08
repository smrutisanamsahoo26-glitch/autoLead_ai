"""Business logic services for conversations and idempotent message ingestion."""

from typing import Any
import uuid

from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.models import User
from conversations.models import Conversation, Message, MessageStatus
from customers.models import Customer
from dealerships.models import Dealership


@transaction.atomic
def create_conversation(
    *,
    dealership: Dealership,
    customer_id: uuid.UUID,
    assigned_to_id: uuid.UUID | None = None,
    channel: str = "web",
    detected_language: str = "en",
    metadata: dict[str, Any] | None = None,
) -> Conversation:
    """Create a tenant-scoped conversation after validating customer and assignee ownership."""
    customer = Customer.objects.filter(id=customer_id, dealership=dealership).first()
    if customer is None:
        raise ValidationError({"customer_id": "Customer not found in this dealership."})

    assigned_to = None
    if assigned_to_id is not None:
        assigned_to = User.objects.filter(
            id=assigned_to_id, dealership=dealership, is_active=True
        ).first()
        if assigned_to is None:
            raise ValidationError({"assigned_to_id": "Assignee not found in this dealership."})

    return Conversation.objects.create(
        dealership=dealership,
        customer=customer,
        assigned_to=assigned_to,
        channel=channel,
        detected_language=detected_language,
        metadata=metadata or {},
    )


@transaction.atomic
def ingest_message(
    *,
    conversation: Conversation,
    sender_type: str,
    sender_user: User | None,
    idempotency_key: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> tuple[Message, bool]:
    """Persist a message idempotently and update conversation last_message_at."""
    existing = Message.objects.filter(
        conversation=conversation, idempotency_key=idempotency_key
    ).first()
    if existing is not None:
        return existing, False

    msg = Message.objects.create(
        dealership_id=conversation.dealership_id,
        conversation=conversation,
        sender_type=sender_type,
        sender_user=sender_user if sender_type != "customer" else None,
        idempotency_key=idempotency_key,
        content=content,
        status=MessageStatus.RECEIVED if sender_type == "customer" else MessageStatus.SENT,
        metadata=metadata or {},
    )
    conversation.last_message_at = msg.created_at
    conversation.save(update_fields=["last_message_at", "updated_at"])
    return msg, True
