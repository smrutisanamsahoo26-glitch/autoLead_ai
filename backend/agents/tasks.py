"""Celery tasks for asynchronous AutoLead LangGraph workflows and background jobs."""

from datetime import timedelta
import logging
import time
from typing import Any

from celery import shared_task
from django.db import OperationalError as DjangoOperationalError
from django.utils import timezone
from langgraph.types import Command

from agents.models import (
    AgentRun,
    AgentRunStatus,
    OutboxEvent,
    OutboxStatus,
    WorkflowExecution,
    WorkflowStatus,
)
from agents.outbox import dispatch_pending_outbox_events, record_dead_letter_job
from ai.graph.workflow import build_autolead_graph
from ai.providers.base import ProviderError, ProviderTimeoutError
from ai.schemas.common import LLMRequest, TaskCategory
from ai.services.llm_service import ModelIntelligenceService
from analytics.services import (
    get_dashboard_conversions,
    get_dashboard_leads,
    get_dashboard_summary,
)
from config.logging import reset_trace_id, set_trace_id
from conversations.models import Message
from evaluations.models import EvaluationDataset, EvaluationResult
from leads.models import FollowUp, FollowUpStatus
from monitoring.metrics import (
    CELERY_TASK_LATENCY_SECONDS,
    CELERY_TASK_RETRIES_TOTAL,
    CELERY_TASKS_TOTAL,
)
from monitoring.models import Notification, NotificationType
from monitoring.telemetry import start_autolead_span

logger = logging.getLogger("autolead.agents.tasks")

TRANSIENT_ERRORS = (ProviderTimeoutError, ProviderError, DjangoOperationalError, TimeoutError)


def _backoff_seconds(retry_count: int) -> int:
    return min(60, 2 ** max(0, retry_count))


def _update_workflow_status(
    workflow_id: str | None,
    **fields: Any,
) -> WorkflowExecution | None:
    if not workflow_id:
        return None
    WorkflowExecution.objects.filter(id=workflow_id).update(**fields)
    return WorkflowExecution.objects.filter(id=workflow_id).first()


@shared_task(name="agents.run_autolead_agent", bind=True)
def run_autolead_agent_task(
    self: object,
    *,
    agent_run_id: str,
    raw_message: str,
    trigger_message_id: str | None = None,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, str]:
    """Execute the 13-node AutoLead LangGraph workflow asynchronously."""
    run = AgentRun.objects.select_related("conversation").get(id=agent_run_id)
    token = set_trace_id(run.trace_id)
    start = time.monotonic()

    try:
        graph = build_autolead_graph(llm_service=llm_service)
        initial_state = {
            "agent_run_id": str(run.id),
            "dealership_id": str(run.dealership_id),
            "conversation_id": str(run.conversation_id),
            "customer_id": str(run.conversation.customer_id),
            "trigger_message_id": trigger_message_id or "",
            "trace_id": run.trace_id,
            "raw_message": raw_message,
        }
        config = {"configurable": {"thread_id": str(run.conversation_id)}}
        graph.invoke(initial_state, config=config)

        elapsed_ms = int((time.monotonic() - start) * 1000)
        AgentRun.objects.filter(id=run.id).update(total_latency_ms=elapsed_ms)
        run.refresh_from_db()
        return {"agent_run_id": str(run.id), "status": run.status}
    except Exception as exc:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        logger.exception("AutoLead agent run failed run_id=%s", agent_run_id)
        AgentRun.objects.filter(id=run.id).update(
            status=AgentRunStatus.FAILED,
            total_latency_ms=elapsed_ms,
            error_message=f"{type(exc).__name__}: {str(exc)[:300]}",
        )
        raise
    finally:
        reset_trace_id(token)


@shared_task(name="agents.resume_autolead_agent", bind=True)
def resume_autolead_agent_task(
    self: object,
    *,
    agent_run_id: str,
    action: str,
    final_response: str | None = None,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, str]:
    """Resume an interrupted AutoLead LangGraph workflow from its PostgreSQL checkpoint."""
    run = AgentRun.objects.get(id=agent_run_id)
    token = set_trace_id(run.trace_id)
    start = time.monotonic()

    try:
        graph = build_autolead_graph(llm_service=llm_service)
        config = {"configurable": {"thread_id": str(run.conversation_id)}}
        graph.invoke(
            Command(resume={"action": action, "final_response": final_response}),
            config=config,
        )
        elapsed_ms = int((time.monotonic() - start) * 1000)
        AgentRun.objects.filter(id=run.id).update(total_latency_ms=run.total_latency_ms + elapsed_ms)
        run.refresh_from_db()
        return {"agent_run_id": str(run.id), "status": run.status}
    except Exception as exc:
        logger.exception("AutoLead agent resume failed run_id=%s", agent_run_id)
        AgentRun.objects.filter(id=run.id).update(
            status=AgentRunStatus.FAILED,
            error_message=f"{type(exc).__name__}: {str(exc)[:300]}",
        )
        raise
    finally:
        reset_trace_id(token)


@shared_task(name="agents.execute_agent_workflow", bind=True, max_retries=3)
def execute_agent_workflow(
    self: Any,
    *,
    workflow_id: str,
    agent_run_id: str,
    raw_message: str,
    trigger_message_id: str | None = None,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, Any]:
    """Execute LangGraph workflow with WorkflowExecution lifecycle, bounded retries, and DLQ."""
    wf = WorkflowExecution.objects.filter(id=workflow_id).first()
    if wf is not None and wf.status == WorkflowStatus.CANCELLED:
        return {"workflow_id": workflow_id, "status": WorkflowStatus.CANCELLED}
    if wf is not None and wf.status == WorkflowStatus.COMPLETED:
        return {"workflow_id": workflow_id, "status": WorkflowStatus.COMPLETED, "idempotent": True}

    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.RUNNING,
        started_at=timezone.now(),
        current_node="normalize_message",
    )
    wf_start = time.monotonic()

    try:
        with start_autolead_span(
            "celery.task.execute_agent_workflow",
            attributes={
                "workflow_id": workflow_id,
                "agent_run_id": agent_run_id,
                "task_id": str(getattr(self.request, "id", "")),
            },
        ):
            res = run_autolead_agent_task(
                agent_run_id=agent_run_id,
                raw_message=raw_message,
                trigger_message_id=trigger_message_id,
                llm_service=llm_service,
            )
        run = AgentRun.objects.get(id=agent_run_id)
        node_trace = list((run.output_state or {}).get("node_trace", []))
        last_node = node_trace[-1] if node_trace else "determine_human_handover"
        final_wf_status = (
            WorkflowStatus.WAITING_FOR_HUMAN
            if run.status == AgentRunStatus.WAITING_APPROVAL
            else WorkflowStatus.COMPLETED
        )
        _update_workflow_status(
            workflow_id,
            status=final_wf_status,
            current_node=last_node,
            completed_at=timezone.now() if final_wf_status == WorkflowStatus.COMPLETED else None,
        )
        CELERY_TASKS_TOTAL.labels(
            task_name="agents.execute_agent_workflow", status=final_wf_status
        ).inc()
        CELERY_TASK_LATENCY_SECONDS.labels(
            task_name="agents.execute_agent_workflow"
        ).observe(time.monotonic() - wf_start)
        return {"workflow_id": workflow_id, "status": final_wf_status, "agent_run": res}

    except TRANSIENT_ERRORS as exc:
        current_retries = getattr(self.request, "retries", 0)
        max_allowed = wf.max_retries if wf else 3
        if current_retries < max_allowed:
            CELERY_TASK_RETRIES_TOTAL.labels(task_name="agents.execute_agent_workflow").inc()
            _update_workflow_status(
                workflow_id,
                status=WorkflowStatus.RETRYING,
                retry_count=current_retries + 1,
                error_type=type(exc).__name__,
                error_message=str(exc)[:400],
            )
            raise self.retry(exc=exc, countdown=_backoff_seconds(current_retries))

        CELERY_TASKS_TOTAL.labels(
            task_name="agents.execute_agent_workflow", status=WorkflowStatus.FAILED
        ).inc()

        _update_workflow_status(
            workflow_id,
            status=WorkflowStatus.FAILED,
            completed_at=timezone.now(),
            retry_count=current_retries,
            error_type=type(exc).__name__,
            error_message=str(exc)[:400],
        )
        record_dead_letter_job(
            workflow=wf,
            task_name="agents.execute_agent_workflow",
            task_id=str(getattr(self.request, "id", "")),
            payload={"workflow_id": workflow_id, "agent_run_id": agent_run_id},
            error=exc,
            retry_count=current_retries,
        )
        raise

    except Exception as exc:
        # Non-retryable poison failure -> immediate dead-letter
        _update_workflow_status(
            workflow_id,
            status=WorkflowStatus.FAILED,
            completed_at=timezone.now(),
            error_type=type(exc).__name__,
            error_message=str(exc)[:400],
        )
        record_dead_letter_job(
            workflow=wf,
            task_name="agents.execute_agent_workflow",
            task_id=str(getattr(self.request, "id", "")),
            payload={"workflow_id": workflow_id, "agent_run_id": agent_run_id},
            error=exc,
            retry_count=getattr(self.request, "retries", 0),
        )
        raise


@shared_task(name="agents.process_incoming_message", bind=True)
def process_incoming_message(
    self: Any,
    *,
    workflow_id: str,
    message_id: str,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, Any]:
    """Process an incoming customer message idempotently and invoke the agent workflow."""
    msg = Message.objects.select_related("conversation").get(id=message_id)
    if msg.ai_processed_at is not None:
        _update_workflow_status(
            workflow_id,
            status=WorkflowStatus.COMPLETED,
            completed_at=timezone.now(),
            execution_metadata={"skipped_duplicate": True, "message_id": message_id},
        )
        return {"workflow_id": workflow_id, "status": WorkflowStatus.COMPLETED, "skipped": True}

    run = AgentRun.objects.create(
        dealership_id=msg.dealership_id,
        conversation=msg.conversation,
        trigger_message=msg,
        trace_id=workflow_id,
        status=AgentRunStatus.RUNNING,
        input_state={"raw_message": msg.content},
    )
    _update_workflow_status(workflow_id, agent_run=run)
    result = execute_agent_workflow(
        workflow_id=workflow_id,
        agent_run_id=str(run.id),
        raw_message=msg.content,
        trigger_message_id=str(msg.id),
        llm_service=llm_service,
    )
    Message.objects.filter(id=msg.id, ai_processed_at__isnull=True).update(
        ai_processed_at=timezone.now()
    )
    return result


@shared_task(name="agents.retry_failed_agent_run", bind=True)
def retry_failed_agent_run(
    self: Any,
    *,
    workflow_id: str,
    agent_run_id: str,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, Any]:
    """Retry a previously FAILED AgentRun."""
    run = AgentRun.objects.get(id=agent_run_id)
    raw_message = (run.input_state or {}).get("raw_message", "")
    AgentRun.objects.filter(id=run.id).update(status=AgentRunStatus.RUNNING, error_message="")
    return execute_agent_workflow(
        workflow_id=workflow_id,
        agent_run_id=str(run.id),
        raw_message=raw_message,
        trigger_message_id=str(run.trigger_message_id) if run.trigger_message_id else None,
        llm_service=llm_service,
    )


@shared_task(name="agents.resume_human_approval", bind=True)
def resume_human_approval(
    self: Any,
    *,
    workflow_id: str,
    agent_run_id: str,
    action: str,
    final_response: str | None = None,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, Any]:
    """Resume a checkpointed LangGraph workflow after human approval."""
    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.RUNNING,
        current_node="determine_human_handover",
    )
    res = resume_autolead_agent_task(
        agent_run_id=agent_run_id,
        action=action,
        final_response=final_response,
        llm_service=llm_service,
    )
    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.COMPLETED,
        current_node="persist_results",
        completed_at=timezone.now(),
    )
    return {"workflow_id": workflow_id, "status": WorkflowStatus.COMPLETED, "agent_run": res}


@shared_task(name="agents.execute_scheduled_followup", bind=True)
def execute_scheduled_followup(
    self: Any,
    *,
    workflow_id: str,
    followup_id: str,
) -> dict[str, Any]:
    """Notify assigned salesperson for a due FollowUp."""
    _update_workflow_status(workflow_id, status=WorkflowStatus.RUNNING, started_at=timezone.now())
    fu = FollowUp.objects.select_related("lead", "assigned_to").get(id=followup_id)
    if fu.assigned_to_id and fu.status == FollowUpStatus.PENDING:
        Notification.objects.create(
            dealership_id=fu.dealership_id,
            recipient_id=fu.assigned_to_id,
            notification_type=NotificationType.FOLLOW_UP_DUE,
            title="Scheduled lead follow-up due",
            body=fu.notes or f"Follow up with lead {fu.lead_id}.",
            metadata={"followup_id": str(fu.id), "lead_id": str(fu.lead_id)},
        )
    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.COMPLETED,
        completed_at=timezone.now(),
    )
    return {"workflow_id": workflow_id, "followup_id": followup_id, "status": WorkflowStatus.COMPLETED}


@shared_task(name="agents.run_evaluation_dataset", bind=True)
def run_evaluation_dataset(
    self: Any,
    *,
    workflow_id: str,
    dataset_id: str,
    llm_service: ModelIntelligenceService | None = None,
) -> dict[str, Any]:
    """Run all EvaluationCases in a dataset and persist EvaluationResult rows."""
    _update_workflow_status(workflow_id, status=WorkflowStatus.RUNNING, started_at=timezone.now())
    dataset = EvaluationDataset.objects.prefetch_related("cases").get(id=dataset_id)
    svc = llm_service or ModelIntelligenceService()
    total = 0
    correct = 0

    for case in dataset.cases.all():
        total += 1
        resp, _ = svc.execute_text(
            LLMRequest(prompt=case.input_text, task_category=TaskCategory.INTENT_CLASSIFICATION)
        )
        predicted = resp.content.strip()
        is_match = predicted == case.expected_intent
        if is_match:
            correct += 1
        EvaluationResult.objects.create(
            dealership_id=dataset.dealership_id,
            dataset=dataset,
            case=case,
            model_name=resp.model,
            predicted_intent=predicted[:64],
            intent_correct=is_match,
            latency_ms=resp.latency_ms,
        )

    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.COMPLETED,
        completed_at=timezone.now(),
        execution_metadata={"dataset_id": dataset_id, "total_cases": total, "correct": correct},
    )
    return {"workflow_id": workflow_id, "total_cases": total, "correct": correct}


@shared_task(name="agents.generate_analytics_report", bind=True)
def generate_analytics_report(
    self: Any,
    *,
    workflow_id: str,
    dealership_id: str,
) -> dict[str, Any]:
    """Generate a tenant-scoped analytics report snapshot asynchronously."""
    import uuid

    _update_workflow_status(workflow_id, status=WorkflowStatus.RUNNING, started_at=timezone.now())
    did = uuid.UUID(dealership_id)
    report = {
        "summary": get_dashboard_summary(did),
        "leads": get_dashboard_leads(did),
        "conversions": get_dashboard_conversions(did),
    }
    _update_workflow_status(
        workflow_id,
        status=WorkflowStatus.COMPLETED,
        completed_at=timezone.now(),
        execution_metadata={"report": report},
    )
    return {"workflow_id": workflow_id, "status": WorkflowStatus.COMPLETED}


@shared_task(name="agents.cleanup_expired_records", bind=True)
def cleanup_expired_records(self: Any, *, retention_days: int = 7) -> dict[str, int]:
    """Clean up old published OutboxEvents and dispatch any pending outbox items."""
    recovered = dispatch_pending_outbox_events(limit=50)
    cutoff = timezone.now() - timedelta(days=retention_days)
    deleted_count, _ = OutboxEvent.objects.filter(
        status=OutboxStatus.PUBLISHED,
        published_at__lt=cutoff,
    ).delete()
    return {"deleted_outbox_events": deleted_count, "recovered_outbox_events": recovered}
