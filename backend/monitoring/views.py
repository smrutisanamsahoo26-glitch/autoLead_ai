"""Health and readiness endpoints verifying real DB and Redis connectivity."""

import logging

from django.db import connections
from django.db.models import Avg, Count, Sum
from django.db.utils import OperationalError
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
import redis
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import UserRole
from accounts.permissions import has_roles, scope_queryset_to_user_dealership
from agents.models import (
    AgentRun,
    AgentRunStatus,
    DeadLetterJob,
    ModelCall,
    WorkflowExecution,
    WorkflowStatus,
)
from audit.models import SecurityEvent

from django.conf import settings

logger = logging.getLogger("autolead.monitoring")

IsMonitoringViewer = has_roles(
    UserRole.SUPER_ADMIN,
    UserRole.DEALERSHIP_ADMIN,
    UserRole.SALES_MANAGER,
    UserRole.AI_OPERATOR,
)


def check_database() -> tuple[bool, str]:
    """Execute a real SELECT 1 query against the default PostgreSQL connection."""
    try:
        conn = connections["default"]
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
        if row and row[0] == 1:
            return True, "ok"
        return False, "unexpected query result"
    except OperationalError as exc:
        logger.error("Database readiness check failed: %s", exc)
        return False, "database unreachable"
    except Exception as exc:
        logger.error("Database readiness check error: %s", exc)
        return False, "database error"


def check_redis() -> tuple[bool, str]:
    """Execute a real PING command against the configured Redis instance."""
    try:
        client = redis.Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        try:
            if client.ping():
                return True, "ok"
            return False, "ping returned false"
        finally:
            client.close()
    except redis.RedisError as exc:
        logger.error("Redis readiness check failed: %s", exc)
        return False, "redis unreachable"
    except Exception as exc:
        logger.error("Redis readiness check error: %s", exc)
        return False, "redis error"


class HealthCheckView(APIView):
    """Liveness probe: confirms Django process is running."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response(
            {
                "status": "ok",
                "service": "autolead-ai-backend",
                "version": "v1",
            },
            status=status.HTTP_200_OK,
        )


class ReadinessCheckView(APIView):
    """Readiness probe: verifies live PostgreSQL and Redis connectivity."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: dict, 503: dict})
    def get(self, request: Request) -> Response:
        db_ok, db_detail = check_database()
        redis_ok, redis_detail = check_redis()

        all_ready = db_ok and redis_ok
        http_status = (
            status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE
        )

        return Response(
            {
                "status": "ready" if all_ready else "not_ready",
                "checks": {
                    "database": {"status": "ok" if db_ok else "error", "detail": db_detail},
                    "redis": {"status": "ok" if redis_ok else "error", "detail": redis_detail},
                },
            },
            status=http_status,
        )


class PrometheusMetricsView(APIView):
    """GET /api/v1/monitoring/metrics/ — Prometheus exposition endpoint."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(exclude=True)
    def get(self, request: Request) -> HttpResponse:
        return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)


class MonitoringOverviewView(APIView):
    """GET /api/v1/monitoring/overview/ — tenant-scoped AgentOps summary."""

    permission_classes = [IsMonitoringViewer]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        user = request.user
        runs_qs = scope_queryset_to_user_dealership(AgentRun.objects.all(), user)  # type: ignore[arg-type]
        calls_qs = scope_queryset_to_user_dealership(ModelCall.objects.all(), user)  # type: ignore[arg-type]
        sec_qs = scope_queryset_to_user_dealership(SecurityEvent.objects.all(), user)  # type: ignore[arg-type]

        total_runs = runs_qs.count()
        handovers = runs_qs.filter(requires_human_review=True).count()
        blocked = runs_qs.filter(status=AgentRunStatus.BLOCKED).count()
        call_agg = calls_qs.aggregate(
            total_calls=Count("id"),
            total_cost_usd=Sum("estimated_cost_usd"),
            avg_latency_ms=Avg("latency_ms"),
        )
        return Response(
            {
                "agent_runs": {
                    "total": total_runs,
                    "blocked": blocked,
                    "human_handovers": handovers,
                    "handover_rate": round(handovers / total_runs, 4) if total_runs else 0.0,
                },
                "model_calls": {
                    "total": call_agg["total_calls"] or 0,
                    "total_cost_usd": str(call_agg["total_cost_usd"] or 0),
                    "avg_latency_ms": round(float(call_agg["avg_latency_ms"] or 0), 2),
                },
                "security_events": {
                    "total": sec_qs.count(),
                    "blocked": sec_qs.filter(blocked=True).count(),
                },
            }
        )


class MonitoringModelsView(APIView):
    """GET /api/v1/monitoring/models/ — per-provider & model performance and cost."""

    permission_classes = [IsMonitoringViewer]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        calls_qs = scope_queryset_to_user_dealership(
            ModelCall.objects.all(),
            request.user,  # type: ignore[arg-type]
        )
        rows = list(
            calls_qs.values("provider", "model_name")
            .annotate(
                call_count=Count("id"),
                avg_latency_ms=Avg("latency_ms"),
                total_prompt_tokens=Sum("prompt_tokens"),
                total_completion_tokens=Sum("completion_tokens"),
                total_cost_usd=Sum("estimated_cost_usd"),
            )
            .order_by("-call_count")
        )
        for r in rows:
            r["avg_latency_ms"] = round(float(r["avg_latency_ms"] or 0), 2)
            r["total_cost_usd"] = str(r["total_cost_usd"] or 0)
        return Response({"results": rows})


class MonitoringWorkersView(APIView):
    """GET /api/v1/monitoring/workers/ — Celery workflow queue depth, failures, and DLQ."""

    permission_classes = [IsMonitoringViewer]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        wf_qs = scope_queryset_to_user_dealership(
            WorkflowExecution.objects.all(),
            request.user,  # type: ignore[arg-type]
        )
        dlq_qs = scope_queryset_to_user_dealership(
            DeadLetterJob.objects.all(),
            request.user,  # type: ignore[arg-type]
        )
        by_status = list(wf_qs.values("status").annotate(count=Count("id")).order_by("status"))
        return Response(
            {
                "queue_depth": wf_qs.filter(
                    status__in=(WorkflowStatus.QUEUED, WorkflowStatus.RETRYING)
                ).count(),
                "total_retries": wf_qs.aggregate(total=Sum("retry_count"))["total"] or 0,
                "dead_letter_unresolved": dlq_qs.filter(resolved=False).count(),
                "by_status": by_status,
            }
        )


class MonitoringAgentRunsView(APIView):
    """GET /api/v1/monitoring/agent-runs/ — recent AgentRuns with trace_id and node_trace."""

    permission_classes = [IsMonitoringViewer]

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        runs = scope_queryset_to_user_dealership(
            AgentRun.objects.order_by("-created_at"),
            request.user,  # type: ignore[arg-type]
        )[:25]
        results = [
            {
                "id": str(r.id),
                "conversation_id": str(r.conversation_id),
                "trace_id": r.trace_id,
                "status": r.status,
                "requires_human_review": r.requires_human_review,
                "total_latency_ms": r.total_latency_ms,
                "node_trace": list((r.output_state or {}).get("node_trace", [])),
                "created_at": r.created_at,
            }
            for r in runs
        ]
        return Response({"results": results})
