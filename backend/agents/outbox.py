"""Transactional outbox and workflow lifecycle service layer."""

import logging
from typing import Any
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from agents.models import (
    AgentRun,
    DeadLetterJob,
    OutboxEvent,
    OutboxStatus,
    WorkflowExecution,
    WorkflowStatus,
)
from config.celery import app as celery_app
from conversations.models import Conversation
from dealerships.models import Dealership

logger = logging.getLogger("autolead.agents.outbox")

WORKFLOW_TYPE_TO_TASK: dict[str, str] = {
    "process_incoming_message": "agents.process_incoming_message",
    "execute_agent_workflow": "agents.execute_agent_workflow",
    "retry_failed_agent_run": "agents.retry_failed_agent_run",
    "resume_human_approval": "agents.resume_human_approval",
    "execute_scheduled_followup": "agents.execute_scheduled_followup",
    "run_evaluation_dataset": "agents.run_evaluation_dataset",
    "generate_analytics_report": "agents.generate_analytics_report",
    "cleanup_expired_records": "agents.cleanup_expired_records",
}


def enqueue_workflow_with_outbox(
    *,
    dealership: Dealership,
    workflow_type: str,
    idempotency_key: str,
    payload: dict[str, Any],
    conversation: Conversation | None = None,
    agent_run: AgentRun | None = None,
    max_retries: int = 3,
) -> tuple[WorkflowExecution, bool]:
    """Atomically persist WorkflowExecution + OutboxEvent and publish on commit."""
    if workflow_type not in WORKFLOW_TYPE_TO_TASK:
        raise ValidationError({"workflow_type": f"Unsupported workflow_type: {workflow_type}"})

    with transaction.atomic():
        existing = WorkflowExecution.objects.filter(
            dealership=dealership,
            workflow_type=workflow_type,
            idempotency_key=idempotency_key,
        ).first()
        if existing is not None:
            return existing, False

        workflow = WorkflowExecution.objects.create(
            dealership=dealership,
            workflow_type=workflow_type,
            idempotency_key=idempotency_key,
            conversation=conversation,
            agent_run=agent_run,
            status=WorkflowStatus.QUEUED,
            max_retries=max_retries,
            execution_metadata={"payload": payload},
        )
        outbox = OutboxEvent.objects.create(
            dealership=dealership,
            event_type=workflow_type,
            aggregate_type="WorkflowExecution",
            aggregate_id=str(workflow.id),
            idempotency_key=f"wf:{dealership.id}:{workflow_type}:{idempotency_key}",
            payload={**payload, "workflow_id": str(workflow.id)},
            status=OutboxStatus.PENDING,
        )
        transaction.on_commit(lambda: publish_outbox_event(outbox.id))
        return workflow, True


def publish_outbox_event(outbox_id: uuid.UUID) -> bool:
    """Publish a pending OutboxEvent to Celery and mark it PUBLISHED."""
    outbox = OutboxEvent.objects.filter(id=outbox_id).first()
    if outbox is None or outbox.status == OutboxStatus.PUBLISHED:
        return True

    task_name = WORKFLOW_TYPE_TO_TASK.get(outbox.event_type)
    if not task_name:
        outbox.status = OutboxStatus.FAILED
        outbox.last_error = f"Unknown event_type={outbox.event_type}"
        outbox.save(update_fields=["status", "last_error", "updated_at"])
        return False

    try:
        async_result = celery_app.send_task(task_name, kwargs=outbox.payload)
        now = timezone.now()
        with transaction.atomic():
            outbox.status = OutboxStatus.PUBLISHED
            outbox.published_at = now
            outbox.attempts += 1
            outbox.save(update_fields=["status", "published_at", "attempts", "updated_at"])

            WorkflowExecution.objects.filter(id=outbox.aggregate_id).update(
                task_id=str(async_result.id)
            )
        return True
    except Exception as exc:
        logger.warning("Outbox publish failed id=%s err=%s", outbox_id, type(exc).__name__)
        outbox.attempts += 1
        outbox.last_error = f"{type(exc).__name__}: {str(exc)[:250]}"
        outbox.save(update_fields=["attempts", "last_error", "updated_at"])
        return False


def dispatch_pending_outbox_events(limit: int = 50) -> int:
    """Recover and publish any pending OutboxEvents that missed initial broker delivery."""
    pending_ids = list(
        OutboxEvent.objects.filter(status=OutboxStatus.PENDING)
        .order_by("created_at")
        .values_list("id", flat=True)[:limit]
    )
    published = 0
    for oid in pending_ids:
        if publish_outbox_event(oid):
            published += 1
    return published


@transaction.atomic
def cancel_workflow(workflow: WorkflowExecution) -> WorkflowExecution:
    """Safely cancel a queued, retrying, or waiting workflow."""
    cancellable = {
        WorkflowStatus.QUEUED,
        WorkflowStatus.RETRYING,
        WorkflowStatus.WAITING_FOR_HUMAN,
    }
    if workflow.status not in cancellable:
        raise ValidationError(
            {"status": f"Cannot cancel workflow in status {workflow.status}."}
        )

    if workflow.task_id:
        try:
            celery_app.control.revoke(workflow.task_id, terminate=False)
        except Exception as exc:
            logger.warning("Celery revoke failed for task_id=%s: %s", workflow.task_id, exc)

    workflow.status = WorkflowStatus.CANCELLED
    workflow.completed_at = timezone.now()
    workflow.save(update_fields=["status", "completed_at", "updated_at"])
    return workflow


def record_dead_letter_job(
    *,
    workflow: WorkflowExecution | None,
    task_name: str,
    task_id: str,
    payload: dict[str, Any],
    error: Exception,
    retry_count: int,
) -> DeadLetterJob:
    """Persist a DeadLetterJob for poison or exhausted-retry tasks."""
    return DeadLetterJob.objects.create(
        dealership_id=workflow.dealership_id if workflow else None,
        workflow=workflow,
        task_name=task_name,
        task_id=task_id,
        payload=payload,
        error_type=type(error).__name__,
        error_message=str(error)[:500],
        retry_count=retry_count,
    )
