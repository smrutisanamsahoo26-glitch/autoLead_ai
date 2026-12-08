"""LangGraph StateGraph assembly for AutoLead AI sales agent."""

from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ai.graph.checkpointer import DjangoPostgresCheckpointSaver
from ai.graph.nodes import AutoLeadAgentNodes
from ai.schemas.agent import AgentGraphState
from ai.services.llm_service import ModelIntelligenceService
from monitoring.telemetry import start_autolead_span


def _traced_node(name: str, fn: Callable[[AgentGraphState], dict[str, Any]]) -> Callable[[AgentGraphState], dict[str, Any]]:
    def _wrapped(state: AgentGraphState) -> dict[str, Any]:
        with start_autolead_span(
            f"langgraph.node.{name}",
            attributes={
                "node_name": name,
                "agent_run_id": state.get("agent_run_id"),
                "conversation_id": state.get("conversation_id"),
                "prompt_version": "v1.0.0",
            },
        ):
            return fn(state)

    return _wrapped


def _route_after_security(state: AgentGraphState) -> str:
    if state.get("security_blocked", False):
        return "persist_results"
    return "classify_intent"


def _route_after_extraction_validation(state: AgentGraphState) -> str:
    if not state.get("extraction_valid", True) and state.get("extraction_retries", 0) <= 2:
        return "extract_lead"
    return "retrieve_inventory"


def _route_after_response_validation(state: AgentGraphState) -> str:
    if not state.get("response_valid", True) and state.get("response_retries", 0) <= 1:
        return "generate_response"
    return "determine_human_handover"


def build_autolead_graph(
    *,
    llm_service: ModelIntelligenceService | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Compile the 13-node AutoLead StateGraph with PostgreSQL checkpointing."""
    nodes = AutoLeadAgentNodes(llm_service or ModelIntelligenceService())
    graph = StateGraph(AgentGraphState)

    node_defs = [
        ("normalize_message", nodes.normalize_message),
        ("detect_language", nodes.detect_language),
        ("load_conversation", nodes.load_conversation),
        ("security_screening", nodes.security_screening),
        ("classify_intent", nodes.classify_intent),
        ("extract_lead", nodes.extract_lead),
        ("validate_extraction", nodes.validate_extraction),
        ("retrieve_inventory", nodes.retrieve_inventory),
        ("apply_business_rules", nodes.apply_business_rules),
        ("generate_response", nodes.generate_response),
        ("validate_response", nodes.validate_response),
        ("determine_human_handover", nodes.determine_human_handover),
        ("persist_results", nodes.persist_results),
    ]
    for node_name, node_fn in node_defs:
        graph.add_node(node_name, _traced_node(node_name, node_fn))

    graph.add_edge(START, "normalize_message")
    graph.add_edge("normalize_message", "detect_language")
    graph.add_edge("detect_language", "load_conversation")
    graph.add_edge("load_conversation", "security_screening")
    graph.add_conditional_edges(
        "security_screening",
        _route_after_security,
        {"persist_results": "persist_results", "classify_intent": "classify_intent"},
    )
    graph.add_edge("classify_intent", "extract_lead")
    graph.add_edge("extract_lead", "validate_extraction")
    graph.add_conditional_edges(
        "validate_extraction",
        _route_after_extraction_validation,
        {"extract_lead": "extract_lead", "retrieve_inventory": "retrieve_inventory"},
    )
    graph.add_edge("retrieve_inventory", "apply_business_rules")
    graph.add_edge("apply_business_rules", "generate_response")
    graph.add_edge("generate_response", "validate_response")
    graph.add_conditional_edges(
        "validate_response",
        _route_after_response_validation,
        {
            "generate_response": "generate_response",
            "determine_human_handover": "determine_human_handover",
        },
    )
    graph.add_edge("determine_human_handover", "persist_results")
    graph.add_edge("persist_results", END)

    return graph.compile(checkpointer=checkpointer or DjangoPostgresCheckpointSaver())
