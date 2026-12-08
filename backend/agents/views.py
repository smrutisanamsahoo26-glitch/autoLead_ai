"""REST API views for triggering, inspecting, tracing, and resuming AutoLead Agent runs."""

import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSalesManagerOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from agents.models import AgentRun, AgentRunStatus, HumanReview, HumanReviewStatus, WorkflowExecution
from agents.outbox import cancel_workflow, enqueue_workflow_with_outbox
from agents.serializers import (
    AgentRunSerializer,
    AgentRunTraceSerializer,
    ResumeAgentRunSerializer,
    RunConversationAgentSerializer,
    WorkflowCreateSerializer,
    WorkflowExecutionSerializer,
)
from agents.tasks import resume_autolead_agent_task, run_autolead_agent_task
from config.logging import get_trace_id
from config.tenancy import resolve_dealership_for_write
from conversations.models import Conversation, Message, MessageSenderType
from conversations.services import ingest_message


class RunConversationAgentView(APIView):
    """POST /api/v1/agents/conversations/{id}/run/ — asynchronously execute LangGraph agent."""

    permission_classes = [IsSalesAgentOrAbove]
    serializer_class = RunConversationAgentSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        conv = scope_queryset_to_user_dealership(
            Conversation.objects.all(),
            request.user,  # type: ignore[arg-type]
        ).filter(id=pk).first()
        if conv is None:
            return Response(
                {"error": {"code": "not_found", "message": "Conversation not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = RunConversationAgentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if msg_id := data.get("message_id"):
            msg = Message.objects.filter(
                id=msg_id, conversation=conv, dealership_id=conv.dealership_id
            ).first()
            if msg is None:
                raise ValidationError({"message_id": "Message not found in this conversation."})
        else:
            msg, _ = ingest_message(
                conversation=conv,
                sender_type=MessageSenderType.CUSTOMER,
                sender_user=None,
                idempotency_key=data["idempotency_key"],
                content=data["message"],
            )

        trace_id = get_trace_id()
        if trace_id == "-":
            trace_id = str(uuid.uuid4())

        run = AgentRun.objects.create(
            dealership_id=conv.dealership_id,
            conversation=conv,
            trigger_message=msg,
            trace_id=trace_id,
            status=AgentRunStatus.RUNNING,
            input_state={"raw_message": msg.content},
        )
        task = run_autolead_agent_task.delay(
            agent_run_id=str(run.id),
            raw_message=msg.content,
            trigger_message_id=str(msg.id),
        )
        return Response(
            {
                "run_id": str(run.id),
                "task_id": str(task.id),
                "status": run.status,
                "trace_id": run.trace_id,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class AgentRunDetailView(generics.RetrieveAPIView):
    """GET /api/v1/agents/runs/{id}/"""

    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    serializer_class = AgentRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            AgentRun.objects.all(),
            self.request.user,  # type: ignore[arg-type]
        )


class AgentRunTraceView(generics.RetrieveAPIView):
    """GET /api/v1/agents/runs/{id}/trace/"""

    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    serializer_class = AgentRunTraceSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            AgentRun.objects.prefetch_related("model_calls", "human_reviews"),
            self.request.user,  # type: ignore[arg-type]
        )


class AgentRunResumeView(APIView):
    """POST /api/v1/agents/runs/{id}/resume/ — resume an interrupted workflow."""

    permission_classes = [IsSalesManagerOrAbove, IsSameDealershipObjectPermission]
    serializer_class = ResumeAgentRunSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        run = scope_queryset_to_user_dealership(
            AgentRun.objects.all(),
            request.user,  # type: ignore[arg-type]
        ).filter(id=pk).first()
        if run is None:
            return Response(
                {"error": {"code": "not_found", "message": "AgentRun not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        if run.status != AgentRunStatus.WAITING_APPROVAL:
            raise ValidationError({"status": "AgentRun is not waiting for approval."})

        serializer = ResumeAgentRunSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        final_response = serializer.validated_data.get("final_response", "")

        status_map = {
            "approve": HumanReviewStatus.APPROVED,
            "edit": HumanReviewStatus.EDITED_APPROVED,
            "reject": HumanReviewStatus.REJECTED,
        }
        with transaction.atomic():
            HumanReview.objects.filter(
                agent_run=run, status=HumanReviewStatus.PENDING
            ).update(
                status=status_map[action],
                final_response=final_response,
                reviewer=request.user,
                reviewed_at=timezone.now(),
            )

        task = resume_autolead_agent_task.delay(
            agent_run_id=str(run.id),
            action=action,
            final_response=final_response,
        )
        return Response(
            {"run_id": str(run.id), "task_id": str(task.id), "action": action},
            status=status.HTTP_202_ACCEPTED,
        )


class WorkflowListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/v1/workflows/ — list or idempotently enqueue async workflows via Outbox."""

    permission_classes = [IsSalesAgentOrAbove]

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            WorkflowExecution.objects.order_by("-created_at"),
            self.request.user,  # type: ignore[arg-type]
        )

    def get_serializer_class(self):  # type: ignore[no-untyped-def]
        if self.request.method == "POST":
            return WorkflowCreateSerializer
        return WorkflowExecutionSerializer

    def create(self, request: Request, *args: object, **kwargs: object) -> Response:
        serializer = WorkflowCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        dealership = resolve_dealership_for_write(
            request.user,  # type: ignore[arg-type]
            data.get("dealership_id"),
        )
        conv = None
        if conv_id := data.get("conversation_id"):
            conv = Conversation.objects.filter(id=conv_id, dealership=dealership).first()
            if conv is None:
                raise ValidationError({"conversation_id": "Conversation not found in dealership."})

        run = None
        if run_id := data.get("agent_run_id"):
            run = AgentRun.objects.filter(id=run_id, dealership=dealership).first()
            if run is None:
                raise ValidationError({"agent_run_id": "AgentRun not found in dealership."})

        workflow, created = enqueue_workflow_with_outbox(
            dealership=dealership,
            workflow_type=data["workflow_type"],
            idempotency_key=data["idempotency_key"],
            payload=data.get("payload", {}),
            conversation=conv,
            agent_run=run,
            max_retries=data.get("max_retries", 3),
        )
        out = WorkflowExecutionSerializer(workflow).data
        return Response(out, status=status.HTTP_202_ACCEPTED if created else status.HTTP_200_OK)


class WorkflowDetailView(generics.RetrieveAPIView):
    """GET /api/v1/workflows/{id}/ — retrieve workflow execution status & metadata."""

    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    serializer_class = WorkflowExecutionSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return scope_queryset_to_user_dealership(
            WorkflowExecution.objects.all(),
            self.request.user,  # type: ignore[arg-type]
        )


class WorkflowCancelView(APIView):
    """POST /api/v1/workflows/{id}/cancel/ — safely cancel a pending/retrying workflow."""

    permission_classes = [IsSalesManagerOrAbove, IsSameDealershipObjectPermission]
    serializer_class = WorkflowExecutionSerializer

    def post(self, request: Request, pk: uuid.UUID) -> Response:
        workflow = scope_queryset_to_user_dealership(
            WorkflowExecution.objects.all(),
            request.user,  # type: ignore[arg-type]
        ).filter(id=pk).first()
        if workflow is None:
            return Response(
                {"error": {"code": "not_found", "message": "Workflow not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        cancelled = cancel_workflow(workflow)
        return Response(WorkflowExecutionSerializer(cancelled).data, status=status.HTTP_200_OK)
