"""Tests for OpenTelemetry tracing, Prometheus metrics, PII safety, and monitoring APIs."""

from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from agents.models import AgentRun, WorkflowExecution
from agents.tasks import execute_agent_workflow
from ai.providers.fake import FakeLLMProvider
from ai.routing.policies import RoutingPolicy
from ai.routing.router import ModelRouter
from ai.schemas.common import LLMRequest, TaskCategory
from conversations.models import Conversation
from customers.models import Customer
from dealerships.models import Dealership
from monitoring.telemetry import (
    clear_exported_spans,
    get_exported_spans,
    start_autolead_span,
)
from tests.test_autolead_agent import ScriptedAgentProvider, _make_llm_service


@pytest.fixture
def obs_env() -> dict[str, Any]:
    d1 = Dealership.objects.create(name="Obs Motors", slug="obs-motors", city="Delhi")
    op = User.objects.create_user(
        email="obs_op@obs.invalid",
        password="Pass!123456",
        full_name="Obs Op",
        dealership=d1,
        role=UserRole.AI_OPERATOR,
    )
    agent = User.objects.create_user(
        email="obs_agent@obs.invalid",
        password="Pass!123456",
        full_name="Obs Agent",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    cust = Customer.objects.create(dealership=d1, full_name="Obs Cust", phone="+910000004401")
    conv = Conversation.objects.create(dealership=d1, customer=cust)
    return {"d1": d1, "op": op, "agent": agent, "conv": conv}


@pytest.mark.django_db
def test_prometheus_metrics_emitted_for_success_and_failure(obs_env: dict[str, Any]) -> None:
    d1: Dealership = obs_env["d1"]
    conv: Conversation = obs_env["conv"]
    op: User = obs_env["op"]

    # 1. Trigger HTTP success (200) and failure (401)
    client = APIClient()
    assert client.get("/api/v1/monitoring/overview/").status_code == 401
    client.force_authenticate(user=op)
    assert client.get("/api/v1/monitoring/overview/").status_code == 200

    # 2. Trigger ModelRouter failure + fallback success
    p_fail = FakeLLMProvider(provider="gemini", failure_mode="error")
    p_ok = FakeLLMProvider(
        provider="openai",
        text_response="Fallback ok",
        input_cost_per_1k_usd=Decimal("0.001"),
        output_cost_per_1k_usd=Decimal("0.002"),
    )
    router = ModelRouter(
        providers={"gemini": p_fail, "openai": p_ok},
        policies={
            TaskCategory.RESPONSE_GENERATION: RoutingPolicy(
                task_category=TaskCategory.RESPONSE_GENERATION,
                candidates=["gemini", "openai"],
                max_retries=0,
            )
        },
        sleep_fn=lambda _: None,
    )
    router.route(LLMRequest(prompt="Hi", task_category=TaskCategory.RESPONSE_GENERATION))

    # 3. Trigger Celery workflow failure metric
    run = AgentRun.objects.create(dealership=d1, conversation=conv, trace_id="obs-fail")
    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="obs-fail-1",
        conversation=conv,
        agent_run=run,
        max_retries=0,
    )
    with patch("agents.tasks.run_autolead_agent_task", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            execute_agent_workflow(
                workflow_id=str(wf.id), agent_run_id=str(run.id), raw_message="Hi"
            )

    metrics_resp = client.get("/api/v1/monitoring/metrics/")
    assert metrics_resp.status_code == 200
    body = metrics_resp.content.decode("utf-8")
    assert "autolead_http_requests_total" in body
    assert "autolead_http_errors_total" in body
    assert "autolead_llm_calls_total" in body
    assert "autolead_llm_fallbacks_total" in body
    assert "autolead_llm_cost_usd_total" in body
    assert "autolead_celery_tasks_total" in body


@pytest.mark.django_db
def test_otel_trace_correlation_and_sensitive_attribute_filtering(
    obs_env: dict[str, Any],
) -> None:
    d1: Dealership = obs_env["d1"]
    conv: Conversation = obs_env["conv"]
    op: User = obs_env["op"]

    clear_exported_spans()
    client = APIClient()
    client.force_authenticate(user=op)
    client.get("/api/v1/health/", HTTP_X_TRACE_ID="trace-corr-999")

    run = AgentRun.objects.create(dealership=d1, conversation=conv, trace_id="trace-corr-999")
    wf = WorkflowExecution.objects.create(
        dealership=d1,
        workflow_type="execute_agent_workflow",
        idempotency_key="obs-corr-1",
        conversation=conv,
        agent_run=run,
    )
    execute_agent_workflow(
        workflow_id=str(wf.id),
        agent_run_id=str(run.id),
        raw_message="Looking for an SUV",
        llm_service=_make_llm_service(ScriptedAgentProvider()),
    )

    with start_autolead_span(
        "sensitive.test",
        attributes={
            "api_key": "sk-must-not-appear",
            "raw_message": "+919876543210",
            "provider": "gemini",
        },
    ):
        pass

    spans = get_exported_spans()
    names = {s.name for s in spans}
    assert "http.request" in names
    assert "celery.task.execute_agent_workflow" in names
    assert "langgraph.node.normalize_message" in names
    assert "llm.provider.call" in names

    # Sensitive attributes stripped
    sens_span = [s for s in spans if s.name == "sensitive.test"][-1]
    assert "api_key" not in sens_span.attributes
    assert "raw_message" not in sens_span.attributes
    assert sens_span.attributes["provider"] == "gemini"


@pytest.mark.django_db
def test_monitoring_api_endpoints_and_rbac(obs_env: dict[str, Any]) -> None:
    op: User = obs_env["op"]
    agent: User = obs_env["agent"]
    client = APIClient()

    client.force_authenticate(user=agent)
    assert client.get("/api/v1/monitoring/overview/").status_code == 403
    assert client.get("/api/v1/monitoring/models/").status_code == 403
    assert client.get("/api/v1/monitoring/workers/").status_code == 403
    assert client.get("/api/v1/monitoring/agent-runs/").status_code == 403

    client.force_authenticate(user=op)
    assert client.get("/api/v1/monitoring/overview/").status_code == 200
    assert client.get("/api/v1/monitoring/models/").status_code == 200
    assert client.get("/api/v1/monitoring/workers/").status_code == 200
    assert client.get("/api/v1/monitoring/agent-runs/").status_code == 200
