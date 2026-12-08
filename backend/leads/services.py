"""Business logic services for leads and lead lifecycle events."""

from typing import Any

from django.db import transaction
from rest_framework.exceptions import ValidationError

from accounts.models import User
from conversations.models import Conversation
from customers.models import Customer
from dealerships.models import Dealership
from leads.models import Lead, LeadEvent, LeadEventType


@transaction.atomic
def create_lead(*, dealership: Dealership, actor_user: User, data: dict[str, Any]) -> Lead:
    """Create a tenant-scoped Lead and record its initial LeadEvent."""
    customer_id = data.pop("customer_id")
    conversation_id = data.pop("conversation_id", None)
    assigned_to_id = data.pop("assigned_to_id", None)

    customer = Customer.objects.filter(id=customer_id, dealership=dealership).first()
    if customer is None:
        raise ValidationError({"customer_id": "Customer not found in this dealership."})

    conversation = None
    if conversation_id is not None:
        conversation = Conversation.objects.filter(
            id=conversation_id, dealership=dealership
        ).first()
        if conversation is None:
            raise ValidationError({"conversation_id": "Conversation not found in this dealership."})

    assigned_to = None
    if assigned_to_id is not None:
        assigned_to = User.objects.filter(
            id=assigned_to_id, dealership=dealership, is_active=True
        ).first()
        if assigned_to is None:
            raise ValidationError({"assigned_to_id": "Assignee not found in this dealership."})

    lead = Lead.objects.create(
        dealership=dealership,
        customer=customer,
        conversation=conversation,
        assigned_to=assigned_to,
        **data,
    )
    LeadEvent.objects.create(
        dealership=dealership,
        lead=lead,
        actor_user=actor_user,
        event_type=LeadEventType.CREATED,
        payload={"status": lead.status, "intent_label": lead.intent_label},
    )
    return lead


@transaction.atomic
def update_lead(*, lead: Lead, actor_user: User, data: dict[str, Any]) -> Lead:
    """Update a Lead and emit appropriate LeadEvent audit entries."""
    old_status = lead.status
    old_assignee_id = lead.assigned_to_id
    old_intent = (lead.intent_label, lead.buying_intent_score)

    if "assigned_to_id" in data:
        assigned_to_id = data.pop("assigned_to_id")
        if assigned_to_id is None:
            lead.assigned_to = None
        else:
            assignee = User.objects.filter(
                id=assigned_to_id, dealership_id=lead.dealership_id, is_active=True
            ).first()
            if assignee is None:
                raise ValidationError({"assigned_to_id": "Assignee not found in this dealership."})
            lead.assigned_to = assignee

    for field, value in data.items():
        setattr(lead, field, value)
    lead.save()

    if lead.status != old_status:
        LeadEvent.objects.create(
            dealership_id=lead.dealership_id,
            lead=lead,
            actor_user=actor_user,
            event_type=LeadEventType.STAGE_CHANGED,
            payload={"from": old_status, "to": lead.status},
        )
    if lead.assigned_to_id != old_assignee_id:
        LeadEvent.objects.create(
            dealership_id=lead.dealership_id,
            lead=lead,
            actor_user=actor_user,
            event_type=LeadEventType.ASSIGNED,
            payload={"assigned_to_id": str(lead.assigned_to_id) if lead.assigned_to_id else None},
        )
    if (lead.intent_label, lead.buying_intent_score) != old_intent:
        LeadEvent.objects.create(
            dealership_id=lead.dealership_id,
            lead=lead,
            actor_user=actor_user,
            event_type=LeadEventType.INTENT_UPDATED,
            payload={
                "intent_label": lead.intent_label,
                "buying_intent_score": str(lead.buying_intent_score),
            },
        )

    return lead
