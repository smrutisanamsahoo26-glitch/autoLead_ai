"""Tests for async Celery workflows, transactional outbox, retries, DLQ, and cancellation."""

from datetime import timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock, patch

from celery.exceptions import Retry
from django.conf import settings
from django.db import OperationalError as DjangoOperationalError
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from agents.models import (
    AgentRun,
    DeadLetterJob,
    OutboxEvent,
    OutboxStatus,
    WorkflowExecution,
    WorkflowStatus,
)
from agents.outbox import dispatch_pending_outbox_events, publish_outbox_event
from agents.tasks import (
    cleanup_expired_records,
    execute_agent_workflow,
    execute_scheduled_followup,
    generate_analytics_report,
    process_incoming_message,
    resume_human_approval,
    retry_failed_agent_run,
    run_evaluation_dataset,
)
from ai.providers.base import ProviderTimeoutError
from conversations.models import Conversation, Message, MessageSenderType
from customers.models import Customer
from dealerships.models import Dealership
from evaluations.models import EvaluationCase, EvaluationDataset, EvaluationResult
from inventory.models import InventoryVehicle
from leads.models import FollowUp, Lead
from monitoring.models import Notification
from tests.test_autolead_agent import ScriptedAgentProvider, _make_llm_service


@pytest.fixture
def wf_env() -> dict[str, Any]:
    d1 = Dealership.objects.create(name="WF Motors", slug="wf-motors", city="Delhi")
    d2 = Dealership.objects.create(name="Other WF", slug="other-wf", city="Mumbai")
    agent = User.objects.create_user(
        email="wf_agent@wf.invalid",
        password="Pass!123456",
        full_name="WF Agent",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    mgr = User.objects.create_user(
        email="wf_mgr@wf.invalid",
        password="Pass!123456",
        full_name="WF Mgr",
        dealership=d1,
        role=UserRole.SALES_MANAGER,
    )
    other_mgr = User.objects.create_user(
        email="other_mgr@wf.invalid",
        password="Pass!123456",
        full_name="Other Mgr",
        dealership=d2,
        role=UserRole.SALES_MANAGER,
    )
    cust = Customer.objects.create(dealership=d1, full_name="WF Cust", phone="+910000007701")
    conv = Conversation.objects.create(dealership=d1, customer=cust, assigned_to=agent)
    InventoryVehicle.objects.create(
        dealership=d1,
        vin="WFVIN0001",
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


def test_celery_worker_reliability_settings() -> None:
    assert settings.CELERY_TASK_ACKS_LATE is True
    assert settings.CELERY_TASK_REJECT_ON_WORKER_LOST is True
    assert settings.CELERY_WORKER_PREFETCH_MULTIPLIER == 1
    assert settings.CELERY_TASK_SOFT_TIME_LIMIT == 60
    assert settings.CELERY_TASK_TIME_LIMIT == 75


@pytest.mark.django_db(transaction=True)
def test_workflow_api_outbox_publication_and_duplicate_idempotency(
    wf_env: dict[str, Any],
) -> None:
    conv: Conversation = wf_env["conv"]
    mgr: User = wf_env["mgr"]
    other_mgr: User = wf_env["other_mgr"]

    client = APIClient()
    client.force_authenticate(user=mgr)

    with patch("agents.outbox.celery_app.send_task") as mock_send:
        mock_send.return_value = MagicMock(id="celery-wf-001")
        r1 = client.post(
            "/api/v1/workflows/",
            {
                "workflow_type": "generate_analytics_report",
                "idempotency_key": "report-dec-08",
                "conversation_id": str(conv.id),
                "payload": {"dealership_id": str(wf_env["d1"].id)},
            },
            format="json",
        )
        assert r1.status_code == 202
        wf_id = r1.json()["workflow_id"]
        mock_send.assert_called_once()

        # Duplicate idempotency_key returns 200 OK with same workflow_id and does NOT re-publish
        r2 = client.post(
            "/api/v1/workflows/",
            {
                "workflow_type": "generate_analytics_report",
                "idempotency_key": "report-dec-08",
                "payload": {"dealership_id": str(wf_env["d1"].id)},
            },
            format="json",
        )
        assert r2.status_code == 200
        assert r2.json()["workflow_id"] == wf_id
        assert mock_send.call_count == 1

    detail = client.get(f"/api/v1/workflows/{wf_id}/")
    assert detail.status_code == 200
    assert detail.json()["task_id"] == "celery-wf-001"
    assert OutboxEvent.objects.filter(aggregate_id=wf_id, status=OutboxStatus.PUBLISHED).exists()

    # Cross-tenant isolation
    client.force_authenticate(user=other_mgr)
    assert client.get(f"/api/v1/workflows/{wf_id}/").status_code == 404
    assert client.post(f"/api/v1/workflows/{wf_id}/cancel/").status_code == 404


@pytest.mark.django_db
def test_outbox_recovery_when_broker_unavailable(wf_env: dict[str, Any]) -> None:
    d1: Dealership = wf_env["d1"]
    wf = WorkflowExecution.objects.create(
        dealership=d1, workflow_type="generate_analytics_report", idempotency_key="recover-1"
    )
    outbox = OutboxEvent.objects.create(
        dealership=d1,
        event_type="generate_analytics_report",
        aggregate_type="WorkflowExecution",
        aggregate_id=str(wf.id),
        idempotency_key="wf:recover-1",
        payload={"workflow_id": str(wf.id), "dealership_id": str(d1.id)},
    )

    with patch("agents.outbox.celery_app.send_task", side_effect=ConnectionError("Redis down")):
        assert publish_outbox_event(outbox.id) is False
    outbox.refresh_from_db()
    assert outbox.status == OutboxStatus.PENDING
    assert outbox.attempts == 1

    # Broker comes back -> recovery dispatches pending event
    with patch("agents.outbox.celery_app.send_task") as mock_send:
        mock_send.return_value = MagicMock(id="recovered-task-1")
        recovered = dispatch_pending_outbox_events()
        assert recovered == 1
    outbox.refresh_from_db()
    assert outbox.status == OutboxStatus.PUBLISHED


@pytest.mark.django_db
def test_retry_backoff_dead_letter_on_timeout_db_failure_and_poison(
    wf_env: dict[str, Any],
) -> None:
    d1: Dealership = wf_env["d1"]
    conv: Conversation = wf_env["conv"]
    run = AgentRun.objects.create(dealership=d1, conversation=conv, trace_id="trace-dlq")
    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="dlq-1",
        conversation=conv,
        agent_run=run,
        max_retries=2,
    )

    # 1. Transient ProviderTimeoutError triggers retry with exponential backoff
    with patch("agents.tasks.run_autolead_agent_task", side_effect=ProviderTimeoutError("timeout")):
        with patch.object(execute_agent_workflow, "retry", side_effect=Retry("retrying")) as mock_retry:
            with pytest.raises(Retry):
                execute_agent_workflow(
                    workflow_id=str(wf.id),
                    agent_run_id=str(run.id),
                    raw_message="Hello",
                )
            mock_retry.assert_called_once()
            assert mock_retry.call_args.kwargs["countdown"] == 1  # 2**0

    wf.refresh_from_db()
    assert wf.status == WorkflowStatus.RETRYING
    assert wf.retry_count == 1
    assert wf.error_type == "ProviderTimeoutError"

    # 2. Database OperationalError when retries exhausted -> FAILED + DeadLetterJob
    wf.max_retries = 0
    wf.save(update_fields=["max_retries"])
    with patch("agents.tasks.run_autolead_agent_task", side_effect=DjangoOperationalError("DB lost")):
        with pytest.raises(DjangoOperationalError):
            execute_agent_workflow(
                workflow_id=str(wf.id),
                agent_run_id=str(run.id),
                raw_message="Hello",
            )

    wf.refresh_from_db()
    assert wf.status == WorkflowStatus.FAILED
    assert DeadLetterJob.objects.filter(workflow=wf, error_type="OperationalError").exists()

    # 3. Retry failed agent run task recovers cleanly
    provider = ScriptedAgentProvider(text_response="Recovered reply.")
    res = retry_failed_agent_run(
        workflow_id=str(wf.id),
        agent_run_id=str(run.id),
        llm_service=_make_llm_service(provider),
    )
    assert res["status"] == WorkflowStatus.COMPLETED


@pytest.mark.django_db
def test_task_cancellation_and_duplicate_message_prevention(wf_env: dict[str, Any]) -> None:
    d1: Dealership = wf_env["d1"]
    conv: Conversation = wf_env["conv"]
    mgr: User = wf_env["mgr"]

    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="cancel-1",
        task_id="celery-cancel-1",
        conversation=conv,
    )

    client = APIClient()
    client.force_authenticate(user=mgr)
    with patch("agents.outbox.celery_app.control.revoke") as mock_revoke:
        resp = client.post(f"/api/v1/workflows/{wf.id}/cancel/")
        assert resp.status_code == 200
        assert resp.json()["status"] == WorkflowStatus.CANCELLED
        mock_revoke.assert_called_once_with("celery-cancel-1", terminate=False)

    # Cancelled workflow does not execute
    res = execute_agent_workflow(
        workflow_id=str(wf.id),
        agent_run_id="00000000-0000-0000-0000-000000000000",
        raw_message="Should not run",
    )
    assert res["status"] == WorkflowStatus.CANCELLED

    # Duplicate message prevention in process_incoming_message
    msg = Message.objects.create(
        dealership=d1,
        conversation=conv,
        sender_type=MessageSenderType.CUSTOMER,
        idempotency_key="processed-msg-1",
        content="Already processed",
        ai_processed_at=timezone.now(),
    )
    wf2 = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="process_incoming_message",
        idempotency_key="proc-dup-1",
        conversation=conv,
    )
    dup_res = process_incoming_message(workflow_id=str(wf2.id), message_id=str(msg.id))
    assert dup_res["skipped"] is True


@pytest.mark.django_db
def test_human_pause_and_checkpoint_resume_via_workflow(wf_env: dict[str, Any]) -> None:
    d1: Dealership = wf_env["d1"]
    conv: Conversation = wf_env["conv"]
    run = AgentRun.objects.create(dealership=d1, conversation=conv, trace_id="trace-wf-hr")
    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="hr-1",
        conversation=conv,
        agent_run=run,
    )
    provider = ScriptedAgentProvider(
        intent="HOT_BUYING",
        extraction_sequence=[{"vehicle_type": "SUV", "budget_max": 1700000, "confidence": 0.9}],
        text_response="Draft quote",
    )
    llm_svc = _make_llm_service(provider)

    res1 = execute_agent_workflow(
        workflow_id=str(wf.id),
        agent_run_id=str(run.id),
        raw_message="Give me a discount on Creta",
        llm_service=llm_svc,
    )
    assert res1["status"] == WorkflowStatus.WAITING_FOR_HUMAN

    res2 = resume_human_approval(
        workflow_id=str(wf.id),
        agent_run_id=str(run.id),
        action="approve",
        final_response="Approved Creta quote.",
        llm_service=llm_svc,
    )
    assert res2["status"] == WorkflowStatus.COMPLETED
    wf.refresh_from_db()
    assert wf.status == WorkflowStatus.COMPLETED
    assert wf.current_node == "persist_results"


@pytest.mark.django_db
def test_followup_evaluation_analytics_and_cleanup_tasks(wf_env: dict[str, Any]) -> None:
    d1: Dealership = wf_env["d1"]
    agent: User = wf_env["agent"]
    cust: Customer = wf_env["cust"]
    conv: Conversation = wf_env["conv"]

    lead = Lead.objects.create(dealership=d1, customer=cust, conversation=conv, assigned_to=agent)
    fu = FollowUp.objects.create(
        dealership=d1,
        lead=lead,
        assigned_to=agent,
        scheduled_for=timezone.now(),
        notes="Call customer",
    )
    wf_fu = WorkflowExecution.objects.create(
        dealership=d1, workflow_type="execute_scheduled_followup", idempotency_key="fu-1"
    )
    execute_scheduled_followup(workflow_id=str(wf_fu.id), followup_id=str(fu.id))
    assert Notification.objects.filter(recipient=agent, dealership=d1).exists()

    ds = EvaluationDataset.objects.create(dealership=d1, name="wf_eval", version="v1")
    EvaluationCase.objects.create(
        dataset=ds, language="en", input_text="Need SUV", expected_intent="WARM_BUYING"
    )
    wf_eval = WorkflowExecution.objects.create(
        dealership=d1, workflow_type="run_evaluation_dataset", idempotency_key="eval-1"
    )
    eval_res = run_evaluation_dataset(
        workflow_id=str(wf_eval.id),
        dataset_id=str(ds.id),
        llm_service=_make_llm_service(ScriptedAgentProvider(text_response="WARM_BUYING")),
    )
    assert eval_res["correct"] == 1
    assert EvaluationResult.objects.filter(dataset=ds).count() == 1

    wf_rep = WorkflowExecution.objects.create(
        dealership=d1, workflow_type="generate_analytics_report", idempotency_key="rep-1"
    )
    generate_analytics_report(workflow_id=str(wf_rep.id), dealership_id=str(d1.id))
    wf_rep.refresh_from_db()
    assert "report" in wf_rep.execution_metadata

    # Cleanup expired published OutboxEvents
    old_outbox = OutboxEvent.objects.create(
        dealership=d1,
        event_type="generate_analytics_report",
        aggregate_type="WorkflowExecution",
        aggregate_id=str(wf_rep.id),
        idempotency_key="old-outbox-1",
        status=OutboxStatus.PUBLISHED,
        published_at=timezone.now() - timedelta(days=10),
    )
    cleanup_res = cleanup_expired_records(retention_days=7)
    assert cleanup_res["deleted_outbox_events"] >= 1
    assert not OutboxEvent.objects.filter(id=old_outbox.id).exists()
