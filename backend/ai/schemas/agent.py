"""Typed LangGraph state and Pydantic schemas for AutoLead Agent."""

from enum import StrEnum
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


class IntentClass(StrEnum):
    """Supported dealership lead intent classes."""

    HOT_BUYING = "HOT_BUYING"
    WARM_BUYING = "WARM_BUYING"
    COLD_BUYING = "COLD_BUYING"
    SERVICE_REQUEST = "SERVICE_REQUEST"
    COMPLAINT = "COMPLAINT"
    GENERAL_QUERY = "GENERAL_QUERY"
    IRRELEVANT = "IRRELEVANT"


class LanguageDetectionOutput(BaseModel):
    """Structured output for language detection."""

    language: Literal["en", "hi", "hinglish"] = "en"
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class IntentClassificationOutput(BaseModel):
    """Structured output for intent classification."""

    intent: IntentClass = IntentClass.GENERAL_QUERY
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    buying_intent_score: float = Field(default=0.3, ge=0.0, le=1.0)
    reasoning: str = ""


class LeadExtractionOutput(BaseModel):
    """Structured output covering all 14 required dealership lead fields."""

    customer_name: str | None = None
    budget_min: float | None = Field(default=None, ge=0)
    budget_max: float | None = Field(default=None, ge=0)
    vehicle_type: str | None = None
    preferred_brand: str | None = None
    preferred_model: str | None = None
    fuel_type: str | None = None
    new_or_used: Literal["new", "used"] | None = None
    purchase_timeline: str | None = None
    location: str | None = None
    test_drive_interest: bool | None = None
    missing_information: list[str] = Field(default_factory=list)
    intent: IntentClass = IntentClass.GENERAL_QUERY
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    uncertainty_indicators: list[str] = Field(default_factory=list)
    changed_fields: list[str] = Field(default_factory=list)


class VerifiedVehicleSnapshot(BaseModel):
    """Verified PostgreSQL vehicle record passed into response generation."""

    id: str
    vin: str
    make: str
    model: str
    variant: str
    year: int
    body_type: str
    fuel_type: str
    transmission: str
    listed_price: str


class ModelCallTelemetry(BaseModel):
    """Per-call telemetry collected during graph execution."""

    task_type: str
    provider: str
    model_name: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: str = "0"
    latency_ms: int = 0
    status: str = "success"


class AgentGraphState(TypedDict, total=False):
    """Typed LangGraph state dictionary shared across all 13 workflow nodes."""

    # Identifiers
    agent_run_id: str
    dealership_id: str
    conversation_id: str
    customer_id: str
    trigger_message_id: str
    trace_id: str

    # Input & normalization
    raw_message: str
    normalized_message: str
    detected_language: str

    # Conversation context
    history_turns: list[dict[str, str]]
    history_summary: str
    existing_lead_data: dict[str, Any]

    # Security screening
    security_blocked: bool
    security_reason: str

    # Intent & extraction
    intent: str
    intent_confidence: float
    buying_intent_score: float
    extracted_lead: dict[str, Any]
    extraction_valid: bool
    extraction_errors: list[str]
    extraction_retries: int

    # Inventory & business rules
    retrieved_inventory: list[dict[str, Any]]
    inventory_mismatch: bool
    business_flags: list[str]
    requires_human_approval: bool
    handover_reason: str

    # Response generation & validation
    drafted_response: str
    response_valid: bool
    response_errors: list[str]
    response_retries: int
    final_response: str

    # HumanLoop approval / resume
    human_decision: dict[str, Any] | None
    conversation_mode: str

    # Telemetry & trace
    node_trace: list[str]
    model_calls: list[dict[str, Any]]
    total_latency_ms: int
    persisted: bool
    error_message: str
