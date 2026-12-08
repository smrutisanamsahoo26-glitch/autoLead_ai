"""Idempotent outbound delivery, opt-out enforcement, and inbound webhook ingestion."""

import re
from typing import Any

from django.db import transaction
from django.utils import timezone

from conversations.channels.base import BaseChannel
from conversations.channels.simulated import SimulatedChannel
from conversations.models import (
    Conversation,
    ConversationMode,
    DeliveryStatus,
    Message,
    MessageDeliveryAttempt,
    MessageSenderType,
    MessageStatus,
)
from conversations.services import ingest_message
from customers.models import Customer
from dealerships.models import Dealership

OPT_OUT_RE = re.compile(r"(?i)^\s*(?:stop|unsubscribe|opt\s*out|cancel\s*messages)\s*$")


@transaction.atomic
def deliver_outbound_message(
    *,
    message: Message,
    channel: BaseChannel | None = None,
    metadata: dict[str, Any] | None = None,
) -> MessageDeliveryAttempt:
    """Send an outbound message idempotently while respecting customer opt-outs."""
    resolved_channel = channel or SimulatedChannel()
    idemp_key = f"out:{message.id}"

    existing_sent = MessageDeliveryAttempt.objects.filter(
        idempotency_key=idemp_key,
        status__in=(DeliveryStatus.SENT, DeliveryStatus.DELIVERED),
    ).first()
    if existing_sent is not None:
        return existing_sent

    customer = Customer.objects.get(id=message.conversation.customer_id)
    if customer.opted_out:
        attempt, _ = MessageDeliveryAttempt.objects.update_or_create(
            idempotency_key=idemp_key,
            defaults={
                "dealership_id": message.dealership_id,
                "message": message,
                "channel": resolved_channel.channel_name,
                "status": DeliveryStatus.SKIPPED_OPT_OUT,
                "error_message": "Customer has opted out of messaging.",
            },
        )
        return attempt

    prior = MessageDeliveryAttempt.objects.filter(idempotency_key=idemp_key).first()
    attempt_num = (prior.attempt_number + 1) if prior else 1

    result = resolved_channel.send_message(
        recipient=customer.phone,
        content=message.content,
        idempotency_key=idemp_key,
        metadata=metadata,
    )

    attempt, _ = MessageDeliveryAttempt.objects.update_or_create(
        idempotency_key=idemp_key,
        defaults={
            "dealership_id": message.dealership_id,
            "message": message,
            "channel": resolved_channel.channel_name,
            "provider_message_id": result.provider_message_id,
            "status": DeliveryStatus.SENT if result.success else DeliveryStatus.FAILED,
            "attempt_number": attempt_num,
            "error_message": result.error_message,
            "provider_payload": result.raw_response,
        },
    )

    message.provider_message_id = result.provider_message_id
    message.status = MessageStatus.SENT if result.success else MessageStatus.FAILED
    message.save(update_fields=["provider_message_id", "status", "updated_at"])
    return attempt


@transaction.atomic
def ingest_inbound_webhook(
    *,
    dealership: Dealership,
    channel_adapter: BaseChannel,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Validate and ingest an inbound channel webhook idempotently, handling opt-out."""
    parsed = channel_adapter.parse_webhook(payload)

    customer, _ = Customer.objects.get_or_create(
        dealership=dealership,
        phone=parsed.sender_phone,
        defaults={"full_name": parsed.sender_name or "Webhook Customer"},
    )

    conv = (
        Conversation.objects.filter(dealership=dealership, customer=customer)
        .exclude(mode=ConversationMode.CLOSED)
        .order_by("-created_at")
        .first()
    )
    if conv is None:
        conv = Conversation.objects.create(
            dealership=dealership,
            customer=customer,
            channel=parsed.channel if parsed.channel in ("web", "whatsapp", "sms", "walk_in") else "web",
        )

    is_opt_out = bool(OPT_OUT_RE.match(parsed.content))
    if is_opt_out and not customer.opted_out:
        customer.opted_out = True
        customer.opted_out_at = timezone.now()
        customer.save(update_fields=["opted_out", "opted_out_at", "updated_at"])

    msg, created = ingest_message(
        conversation=conv,
        sender_type=MessageSenderType.CUSTOMER,
        sender_user=None,
        idempotency_key=parsed.provider_message_id,
        content=parsed.content,
        metadata={"channel": parsed.channel, "opt_out": is_opt_out},
    )
    if created and not msg.provider_message_id:
        msg.provider_message_id = parsed.provider_message_id
        msg.save(update_fields=["provider_message_id", "updated_at"])

    return {
        "created": created,
        "message_id": str(msg.id),
        "conversation_id": str(conv.id),
        "customer_id": str(customer.id),
        "opted_out": customer.opted_out,
    }
