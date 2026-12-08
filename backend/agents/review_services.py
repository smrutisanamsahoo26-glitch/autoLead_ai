"""Service layer for HumanLoop review decisions and conversation assignment."""

import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.audit import record_audit_event
from accounts.models import User
from agents.models import (
    AgentRunStatus,
    HumanReview,
    HumanReviewStatus,
    WorkflowExecution,
)
from agents.outbox import enqueue_workflow_with_outbox
from conversations.models import Conversation
from dealerships.models import Dealership
from monitoring.models import Notification, NotificationType


def _ensure_pending(review: HumanReview) -> None:
    if review.status != HumanReviewStatus.PENDING:
        raise ValidationError({"status": f"Review already finalized with status={review.status}."})


def _enqueue_resume_if_waiting(
    *,
    review: HumanReview,
    action: str,
    final_response: str,
) -> WorkflowExecution | None:
    if review.agent_run.status != AgentRunStatus.WAITING_APPROVAL:
        return None
    dealership = Dealership.objects.get(id=review.dealership_id)
    wf, _ = enqueue_workflow_with_outbox(
        dealership=dealership,
        workflow_type="resume_human_approval",
        idempotency_key=f"review:{review.id}:{action}",
        conversation=review.conversation,
        agent_run=review.agent_run,
        payload={
            "agent_run_id": str(review.agent_run_id),
            "action": action,
            "final_response": final_response,
        },
    )
    return wf


@transaction.atomic
def approve_review(*, review: HumanReview, reviewer: User) -> tuple[HumanReview, WorkflowExecution | None]:
    """Approve the AI-drafted response and resume the interrupted workflow."""
    _ensure_pending(review)
    review.status = HumanReviewStatus.APPROVED
    review.final_response = review.drafted_response
    review.reviewer = reviewer
    review.reviewed_at = timezone.now()
    review.save(update_fields=["status", "final_response", "reviewer", "reviewed_at", "updated_at"])

    record_audit_event(
        action="humanloop.review_approved",
        resource_type="HumanReview",
        resource_id=str(review.id),
        actor_user=reviewer,
        dealership_id=review.dealership_id,
        metadata={"agent_run_id": str(review.agent_run_id)},
    )
    wf = _enqueue_resume_if_waiting(
        review=review, action="approve", final_response=review.final_response
    )
    return review, wf


@transaction.atomic
def edit_and_approve_review(
    *, review: HumanReview, reviewer: User, final_response: str
) -> tuple[HumanReview, WorkflowExecution | None]:
    """Preserve human edits, mark EDITED_APPROVED, and resume the workflow."""
    _ensure_pending(review)
    cleaned = final_response.strip()
    if not cleaned:
        raise ValidationError({"final_response": "Edited response cannot be empty."})

    review.status = HumanReviewStatus.EDITED_APPROVED
    review.final_response = cleaned
    review.reviewer = reviewer
    review.reviewed_at = timezone.now()
    review.save(update_fields=["status", "final_response", "reviewer", "reviewed_at", "updated_at"])

    record_audit_event(
        action="humanloop.review_edited_approved",
        resource_type="HumanReview",
        resource_id=str(review.id),
        actor_user=reviewer,
        dealership_id=review.dealership_id,
        metadata={"agent_run_id": str(review.agent_run_id)},
    )
    wf = _enqueue_resume_if_waiting(review=review, action="edit", final_response=cleaned)
    return review, wf


@transaction.atomic
def reject_review(
    *,
    review: HumanReview,
    reviewer: User,
    rejection_reason: str = "",
    request_regeneration: bool = False,
) -> tuple[HumanReview, WorkflowExecution | None]:
    """Reject a drafted response (handover to human or request regeneration)."""
    _ensure_pending(review)
    review.reviewer = reviewer
    review.reviewed_at = timezone.now()

    if request_regeneration:
        review.status = HumanReviewStatus.REGENERATION_REQUESTED
        review.save(update_fields=["status", "reviewer", "reviewed_at", "updated_at"])
        record_audit_event(
            action="humanloop.regeneration_requested",
            resource_type="HumanReview",
            resource_id=str(review.id),
            actor_user=reviewer,
            dealership_id=review.dealership_id,
            metadata={"reason": rejection_reason},
        )
        dealership = Dealership.objects.get(id=review.dealership_id)
        wf, _ = enqueue_workflow_with_outbox(
            dealership=dealership,
            workflow_type="retry_failed_agent_run",
            idempotency_key=f"regen:{review.id}",
            conversation=review.conversation,
            agent_run=review.agent_run,
            payload={"agent_run_id": str(review.agent_run_id)},
        )
        return review, wf

    review.status = HumanReviewStatus.REJECTED
    review.save(update_fields=["status", "reviewer", "reviewed_at", "updated_at"])
    record_audit_event(
        action="humanloop.review_rejected",
        resource_type="HumanReview",
        resource_id=str(review.id),
        actor_user=reviewer,
        dealership_id=review.dealership_id,
        metadata={"reason": rejection_reason},
    )
    wf = _enqueue_resume_if_waiting(review=review, action="reject", final_response="")
    return review, wf


@transaction.atomic
def assign_conversation(
    *,
    conversation: Conversation,
    assignee_id: uuid.UUID,
    actor_user: User,
) -> Conversation:
    """Assign a conversation to an active salesperson in the same dealership."""
    assignee = User.objects.filter(
        id=assignee_id,
        dealership_id=conversation.dealership_id,
        is_active=True,
    ).first()
    if assignee is None:
        raise ValidationError({"assigned_to_id": "Assignee not found in this dealership."})

    conversation.assigned_to = assignee
    conversation.save(update_fields=["assigned_to", "updated_at"])

    record_audit_event(
        action="humanloop.conversation_assigned",
        resource_type="Conversation",
        resource_id=str(conversation.id),
        actor_user=actor_user,
        dealership_id=conversation.dealership_id,
        metadata={"assigned_to_id": str(assignee.id)},
    )
    Notification.objects.create(
        dealership_id=conversation.dealership_id,
        recipient=assignee,
        notification_type=NotificationType.HANDOVER_ASSIGNED,
        title="Conversation assigned to you",
        body=f"Conversation {conversation.id} was assigned by {actor_user.full_name}.",
        metadata={"conversation_id": str(conversation.id)},
    )
    return conversation
