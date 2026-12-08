"""Tests for HumanLoop review workflows, conversation assignment, and messaging channels."""

from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from agents.models import (
    AgentRun,
    AgentRunStatus,
    HumanReview,
    HumanReviewStatus,
)
from agents.tasks import execute_agent_workflow, resume_human_approval
from audit.models import AuditLog
from conversations.channels import (
    ChannelNotConfiguredError,
    SMSChannel,
    SimulatedChannel,
    WhatsAppChannel,
)
from conversations.messaging_service import deliver_outbound_message
from conversations.models import (
    Conversation,
    DeliveryStatus,
    Message,
    MessageDeliveryAttempt,
    MessageSenderType,
    MessageStatus,
)
from customers.models import Customer
from dealerships.models import Dealership
from inventory.models import InventoryVehicle
from monitoring.models import Notification
from tests.test_autolead_agent import ScriptedAgentProvider, _make_llm_service


@pytest.fixture
def hl_env() -> dict[str, Any]:
    d1 = Dealership.objects.create(name="HL Motors", slug="hl-motors", city="Delhi")
    d2 = Dealership.objects.create(name="Other HL", slug="other-hl", city="Mumbai")
    agent = User.objects.create_user(
        email="hl_agent@hl.invalid",
        password="Pass!123456",
        full_name="HL Agent",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    mgr = User.objects.create_user(
        email="hl_mgr@hl.invalid",
        password="Pass!123456",
        full_name="HL Manager",
        dealership=d1,
        role=UserRole.SALES_MANAGER,
    )
    other_mgr = User.objects.create_user(
        email="other_mgr@hl.invalid",
        password="Pass!123456",
        full_name="Other Manager",
        dealership=d2,
        role=UserRole.SALES_MANAGER,
    )
    cust = Customer.objects.create(dealership=d1, full_name="HL Cust", phone="+910000006601")
    conv = Conversation.objects.create(dealership=d1, customer=cust)
    InventoryVehicle.objects.create(
        dealership=d1,
        vin="HLVIN0001",
        make="Hyundai",
        model="Creta",
        year=2025,
        body_type="SUV",
        fuel_type="petrol",
        transmission="automatic",
        listed_price=Decimal("1600000.00"),
    )
    return {
        "d1": d1,
        "d2": d2,
        "agent": agent,
        "mgr": mgr,
        "other_mgr": other_mgr,
        "cust": cust,
        "conv": conv,
    }


@pytest.mark.django_db(transaction=True)
def test_review_queue_approve_edit_and_workflow_resume(hl_env: dict[str, Any]) -> None:
    d1: Dealership = hl_env["d1"]
    conv: Conversation = hl_env["conv"]
    mgr: User = hl_env["mgr"]
    other_mgr: User = hl_env["other_mgr"]

    run = AgentRun.objects.create(dealership=d1, conversation=conv, trace_id="trace-hl-1")
    provider = ScriptedAgentProvider(
        intent="HOT_BUYING",
        extraction_sequence=[{"vehicle_type": "SUV", "budget_max": 1700000, "confidence": 0.9}],
        text_response="Original AI draft.",
    )
    llm_svc = _make_llm_service(provider)

    # Trigger workflow that pauses for human approval
    from agents.models import WorkflowExecution

    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="hl-wf-1",
        conversation=conv,
        agent_run=run,
    )
    execute_agent_workflow(
        workflow_id=str(wf.id),
        agent_run_id=str(run.id),
        raw_message="Can I get a discount on Creta?",
        llm_service=llm_svc,
    )
    review = HumanReview.objects.get(agent_run=run)
    assert review.status == HumanReviewStatus.PENDING

    client = APIClient()
    client.force_authenticate(user=mgr)

    # Pending queue lists it
    pending = client.get("/api/v1/reviews/pending/")
    assert pending.status_code == 200
    assert pending.json()["count"] == 1

    # Detail endpoint works
    assert client.get(f"/api/v1/reviews/{review.id}/").status_code == 200

    # Cross-tenant manager cannot see it
    client.force_authenticate(user=other_mgr)
    assert client.get(f"/api/v1/reviews/{review.id}/").status_code == 404

    # Edit & approve preserves human text and enqueues resume
    client.force_authenticate(user=mgr)
    with patch("agents.outbox.celery_app.send_task") as mock_send:
        mock_send.return_value = MagicMock(id="resume-task-1")
        edit_resp = client.post(
            f"/api/v1/reviews/{review.id}/edit/",
            {"final_response": "Human-edited verified offer: Creta SX at ₹16,00,000."},
            format="json",
        )
        assert edit_resp.status_code == 200
        assert edit_resp.json()["status"] == HumanReviewStatus.EDITED_APPROVED
        mock_send.assert_called_once()

    review.refresh_from_db()
    assert review.reviewer_id == mgr.id
    assert review.reviewed_at is not None
    assert AuditLog.objects.filter(action="humanloop.review_edited_approved").exists()

    # Execute resume task from saved PostgreSQL checkpoint
    resume_human_approval(
        workflow_id=edit_resp.json()["workflow_id"],
        agent_run_id=str(run.id),
        action="edit",
        final_response=review.final_response,
        llm_service=llm_svc,
    )
    assert Message.objects.filter(
        conversation=conv,
        content="Human-edited verified offer: Creta SX at ₹16,00,000.",
    ).exists()


@pytest.mark.django_db
def test_review_approve_reject_regeneration_and_assign(hl_env: dict[str, Any]) -> None:
    d1: Dealership = hl_env["d1"]
    conv: Conversation = hl_env["conv"]
    agent: User = hl_env["agent"]
    mgr: User = hl_env["mgr"]
    other_mgr: User = hl_env["other_mgr"]

    run1 = AgentRun.objects.create(
        dealership=d1, conversation=conv, trace_id="t1", status=AgentRunStatus.COMPLETED
    )
    rev_approve = HumanReview.objects.create(
        dealership=d1,
        agent_run=run1,
        conversation=conv,
        reason="check",
        drafted_response="Approved draft",
    )
    rev_reject = HumanReview.objects.create(
        dealership=d1,
        agent_run=run1,
        conversation=conv,
        reason="check2",
        drafted_response="Bad draft",
    )
    rev_regen = HumanReview.objects.create(
        dealership=d1,
        agent_run=run1,
        conversation=conv,
        reason="check3",
        drafted_response="Retry draft",
    )

    client = APIClient()
    client.force_authenticate(user=mgr)

    # Approve
    r_app = client.post(f"/api/v1/reviews/{rev_approve.id}/approve/")
    assert r_app.status_code == 200
    assert r_app.json()["status"] == HumanReviewStatus.APPROVED

    # Reject
    r_rej = client.post(
        f"/api/v1/reviews/{rev_reject.id}/reject/",
        {"reason": "Needs manual call"},
        format="json",
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["status"] == HumanReviewStatus.REJECTED

    # Request regeneration
    with patch("agents.outbox.celery_app.send_task") as mock_send:
        mock_send.return_value = MagicMock(id="regen-task-1")
        r_reg = client.post(
            f"/api/v1/reviews/{rev_regen.id}/reject/",
            {"reason": "Try again", "request_regeneration": True},
            format="json",
        )
        assert r_reg.status_code == 200
        assert r_reg.json()["status"] == HumanReviewStatus.REGENERATION_REQUESTED

    # Assign conversation
    assign_ok = client.post(
        f"/api/v1/conversations/{conv.id}/assign/",
        {"assigned_to_id": str(agent.id)},
        format="json",
    )
    assert assign_ok.status_code == 200
    assert assign_ok.json()["assigned_to"] == str(agent.id)
    assert Notification.objects.filter(recipient=agent).exists()
    assert AuditLog.objects.filter(action="humanloop.conversation_assigned").exists()

    # Cross-dealership assignee rejected
    assign_bad = client.post(
        f"/api/v1/conversations/{conv.id}/assign/",
        {"assigned_to_id": str(other_mgr.id)},
        format="json",
    )
    assert assign_bad.status_code == 400


@pytest.mark.django_db
def test_channel_adapters_webhook_opt_out_and_delivery_safety(hl_env: dict[str, Any]) -> None:
    d1: Dealership = hl_env["d1"]
    cust: Customer = hl_env["cust"]
    conv: Conversation = hl_env["conv"]

    # Adapter configuration checks
    assert SimulatedChannel().is_configured() is True
    assert WhatsAppChannel(api_token="", phone_number_id="").is_configured() is False
    assert SMSChannel(api_key="").is_configured() is False
    with pytest.raises(ChannelNotConfiguredError):
        WhatsAppChannel(api_token="", phone_number_id="").send_message(
            recipient="+910000006601", content="Hi", idempotency_key="wa-1"
        )
    with pytest.raises(ChannelNotConfiguredError):
        SMSChannel(api_key="").send_message(
            recipient="+910000006601", content="Hi", idempotency_key="sms-1"
        )

    # Webhook ingestion & duplicate delivery idempotency
    client = APIClient()
    w1 = client.post(
        "/api/v1/conversations/webhooks/inbound/",
        {
            "dealership_slug": d1.slug,
            "channel": "simulated",
            "provider_message_id": "wh-msg-001",
            "customer_phone": "+910000006601",
            "content": "Hi, looking for a car",
        },
        format="json",
    )
    assert w1.status_code == 201
    assert w1.json()["created"] is True

    w1_dup = client.post(
        "/api/v1/conversations/webhooks/inbound/",
        {
            "dealership_slug": d1.slug,
            "channel": "simulated",
            "provider_message_id": "wh-msg-001",
            "customer_phone": "+910000006601",
            "content": "Hi, looking for a car",
        },
        format="json",
    )
    assert w1_dup.status_code == 200
    assert w1_dup.json()["created"] is False

    # Outbound delivery: failed delivery recorded, then succeeded & deduplicated
    out_msg = Message.objects.create(
        dealership=d1,
        conversation=conv,
        sender_type=MessageSenderType.AI,
        idempotency_key="out-msg-1",
        content="Here is your quote",
    )
    fail_attempt = deliver_outbound_message(
        message=out_msg, metadata={"simulate_failure": True}
    )
    assert fail_attempt.status == DeliveryStatus.FAILED
    out_msg.refresh_from_db()
    assert out_msg.status == MessageStatus.FAILED

    ok_attempt = deliver_outbound_message(message=out_msg)
    assert ok_attempt.status == DeliveryStatus.SENT
    assert ok_attempt.provider_message_id.startswith("sim_")
    assert ok_attempt.attempt_number == 2

    # Duplicate outbound send is prevented
    dup_attempt = deliver_outbound_message(message=out_msg)
    assert dup_attempt.id == ok_attempt.id
    assert MessageDeliveryAttempt.objects.filter(message=out_msg).count() == 1

    # Opt-out webhook sets customer.opted_out=True and blocks future outbound sends
    opt_out_resp = client.post(
        "/api/v1/conversations/webhooks/inbound/",
        {
            "dealership_slug": d1.slug,
            "channel": "simulated",
            "provider_message_id": "wh-msg-stop",
            "customer_phone": cust.phone,
            "content": "STOP",
        },
        format="json",
    )
    assert opt_out_resp.status_code == 201
    assert opt_out_resp.json()["opted_out"] is True

    out_msg2 = Message.objects.create(
        dealership=d1,
        conversation=conv,
        sender_type=MessageSenderType.AI,
        idempotency_key="out-msg-2",
        content="Follow up",
    )
    skipped = deliver_outbound_message(message=out_msg2)
    assert skipped.status == DeliveryStatus.SKIPPED_OPT_OUT
