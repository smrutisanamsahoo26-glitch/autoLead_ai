"""Celery tasks for asynchronous AutoLead LangGraph agent execution."""

import logging
import time

from celery import shared_task
from langgraph.types import Command

from agents.models import AgentRun, AgentRunStatus
from ai.graph.workflow import build_autolead_graph
from ai.services.llm_service import ModelIntelligenceService
from config.logging import reset_trace_id, set_trace_id

logger = logging.getLogger("autolead.agents.tasks")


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
    """Resume an interrupted AutoLead LangGraph workflow after HumanReview."""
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
