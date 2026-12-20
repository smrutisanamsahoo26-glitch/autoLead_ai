"""Model-level tests for relationships, constraints, deletion rules, isolation, and seeding."""

from decimal import Decimal
import uuid

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import override_settings

from accounts.models import User, UserRole
from agents.models import (
    AgentRun,
    HumanReview,
    ModelCall,
    PromptVersion,
)
from audit.models import AuditLog
from conversations.models import Conversation, Message, MessageSenderType
from customers.models import Customer
from dealerships.models import Dealership
from evaluations.models import EvaluationCase, EvaluationDataset, EvaluationResult
from inventory.models import InventoryVehicle
from leads.models import FollowUp, Lead, LeadEvent, LeadEventType
from monitoring.models import Notification, NotificationType


@pytest.mark.django_db
def test_uuid_primary_keys_and_core_relationships() -> None:
    d1 = Dealership.objects.create(name="Test Motors", slug="test-motors", city="Pune")
    user = User.objects.create_user(
        email="rep@test.invalid",
        password="TestPass123!",
        full_name="Rep One",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    cust = Customer.objects.create(
        dealership=d1, full_name="Aarav", phone="+910000000101"
    )
    c1 = Conversation.objects.create(dealership=d1, customer=cust, assigned_to=user)
    c2 = Conversation.objects.create(dealership=d1, customer=cust, assigned_to=user)
    assert cust.conversations.count() == 2

    m1 = Message.objects.create(
        dealership=d1,
        conversation=c1,
        sender_type=MessageSenderType.CUSTOMER,
        idempotency_key="k1",
        content="Hello",
    )
    m2 = Message.objects.create(
        dealership=d1,
        conversation=c1,
        sender_type=MessageSenderType.AI,
        idempotency_key="k2",
        content="Hi there",
    )
    assert c1.messages.count() == 2

    lead1 = Lead.objects.create(dealership=d1, customer=cust, conversation=c1)
    Lead.objects.create(dealership=d1, customer=cust, conversation=c2)
    assert cust.leads.count() == 2

    LeadEvent.objects.create(
        dealership=d1, lead=lead1, event_type=LeadEventType.CREATED
    )
    LeadEvent.objects.create(
        dealership=d1, lead=lead1, event_type=LeadEventType.INTENT_UPDATED
    )
    assert lead1.events.count() == 2

    pv = PromptVersion.objects.create(
        name="core", version="v1", system_prompt="Be helpful."
    )
    run = AgentRun.objects.create(
        dealership=d1,
        conversation=c1,
        trigger_message=m1,
        prompt_version=pv,
        trace_id="trace-1",
    )
    ModelCall.objects.create(
        dealership=d1,
        agent_run=run,
        task_type="intent",
        provider="mock",
        model_name="mock-1",
    )
    ModelCall.objects.create(
        dealership=d1,
        agent_run=run,
        task_type="response",
        provider="mock",
        model_name="mock-2",
    )
    assert run.model_calls.count() == 2

    review = HumanReview.objects.create(
        dealership=d1,
        agent_run=run,
        conversation=c1,
        message=m2,
        reason="discount_request",
        drafted_response="10% off",
    )
    assert run.human_reviews.count() == 1
    assert isinstance(review.id, uuid.UUID)
    assert isinstance(d1.id, uuid.UUID)


@pytest.mark.django_db
def test_unique_constraints_and_idempotency() -> None:
    d1 = Dealership.objects.create(name="D1", slug="d1", city="Delhi")
    d2 = Dealership.objects.create(name="D2", slug="d2", city="Mumbai")
    cust = Customer.objects.create(dealership=d1, full_name="C1", phone="+910000000201")
    conv = Conversation.objects.create(dealership=d1, customer=cust)

    Message.objects.create(
        dealership=d1,
        conversation=conv,
        sender_type=MessageSenderType.CUSTOMER,
        idempotency_key="dup-key",
        content="First",
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Message.objects.create(
                dealership=d1,
                conversation=conv,
                sender_type=MessageSenderType.CUSTOMER,
                idempotency_key="dup-key",
                content="Duplicate",
            )

    InventoryVehicle.objects.create(
        dealership=d1,
        vin="VIN123",
        make="Tata",
        model="Nexon",
        year=2025,
        body_type="SUV",
        fuel_type="ev",
        transmission="automatic",
        listed_price=Decimal("1500000.00"),
    )
    # Same VIN allowed in a different dealership
    v2 = InventoryVehicle.objects.create(
        dealership=d2,
        vin="VIN123",
        make="Tata",
        model="Nexon",
        year=2025,
        body_type="SUV",
        fuel_type="ev",
        transmission="automatic",
        listed_price=Decimal("1520000.00"),
    )
    assert v2.dealership_id == d2.id

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            InventoryVehicle.objects.create(
                dealership=d1,
                vin="VIN123",
                make="Tata",
                model="Nexon",
                year=2025,
                body_type="SUV",
                fuel_type="ev",
                transmission="automatic",
                listed_price=Decimal("1500000.00"),
            )


@pytest.mark.django_db
def test_deletion_policies_and_tenant_isolation() -> None:
    d1 = Dealership.objects.create(name="D1", slug="del-d1", city="Delhi")
    d2 = Dealership.objects.create(name="D2", slug="del-d2", city="Mumbai")
    User.objects.create_user(
        email="protect@test.invalid",
        password="Pass123!",
        full_name="Protected User",
        dealership=d1,
    )

    with pytest.raises(ProtectedError):
        d1.delete()

    c1 = Customer.objects.create(dealership=d1, full_name="C1", phone="+910000000301")
    c2 = Customer.objects.create(dealership=d2, full_name="C2", phone="+910000000302")

    assert list(Customer.objects.for_dealership(d1.id)) == [c1]
    assert list(Customer.objects.for_dealership(d2.id)) == [c2]

    conv = Conversation.objects.create(dealership=d1, customer=c1)
    Message.objects.create(
        dealership=d1,
        conversation=conv,
        sender_type=MessageSenderType.CUSTOMER,
        idempotency_key="cascade-1",
        content="Cascade test",
    )
    conv.delete()
    assert Message.objects.for_dealership(d1.id).count() == 0


@pytest.mark.django_db
def test_evaluation_audit_followup_notification_models() -> None:
    d1 = Dealership.objects.create(name="D1", slug="eval-d1", city="Delhi")
    u1 = User.objects.create_user(
        email="eval@test.invalid", password="Pass123!", full_name="Eval User", dealership=d1
    )
    cust = Customer.objects.create(dealership=d1, full_name="EC", phone="+910000000401")
    lead = Lead.objects.create(dealership=d1, customer=cust)
    FollowUp.objects.create(
        dealership=d1,
        lead=lead,
        assigned_to=u1,
        scheduled_for="2026-12-10T10:00:00Z",
    )
    Notification.objects.create(
        dealership=d1,
        recipient=u1,
        notification_type=NotificationType.FOLLOW_UP_DUE,
        title="Follow up",
    )
    AuditLog.objects.create(
        dealership=d1, actor_user=u1, action="test_action", resource_type="Lead"
    )
    ds = EvaluationDataset.objects.create(name="ds", version="v1")
    case = EvaluationCase.objects.create(
        dataset=ds, language="en", input_text="Need SUV", expected_intent="inquiry"
    )
    res = EvaluationResult.objects.create(
        dealership=d1,
        dataset=ds,
        case=case,
        model_name="mock-1",
        predicted_intent="inquiry",
        intent_correct=True,
    )
    assert res.intent_correct is True


@pytest.mark.django_db
def test_seed_demo_data_command_is_idempotent_and_meets_counts() -> None:
    call_command("seed_demo_data")
    # Run twice to verify idempotency
    call_command("seed_demo_data")

    assert Dealership.objects.count() == 2
    assert User.objects.filter(role=UserRole.SALES_AGENT).count() == 5
    assert Customer.objects.count() == 30
    assert Conversation.objects.count() == 30
    assert InventoryVehicle.objects.count() == 50
    assert Lead.objects.count() == 30
    assert Message.objects.count() == 60


@pytest.mark.django_db
def test_seed_demo_data_command_is_disabled_when_not_explicitly_allowed() -> None:
    with override_settings(DEMO_SEEDING_ALLOWED=False):
        with pytest.raises(CommandError, match="disabled"):
            call_command("seed_demo_data")
