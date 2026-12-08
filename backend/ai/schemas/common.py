"""Common Pydantic input/output contracts for the LLM provider & router layer."""

from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TaskCategory(StrEnum):
    """Supported AI task categories for model routing."""

    LANGUAGE_DETECTION = "language_detection"
    INTENT_CLASSIFICATION = "intent_classification"
    LEAD_EXTRACTION = "lead_extraction"
    RESPONSE_GENERATION = "response_generation"
    COMPLEX_REASONING = "complex_reasoning"
    OUTPUT_VALIDATION = "output_validation"


class CircuitState(StrEnum):
    """Circuit breaker states per provider/model."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class TokenUsage(BaseModel):
    """Cumulative or per-call token usage."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class ModelInfo(BaseModel):
    """Static capabilities and pricing metadata for a provider model."""

    provider: str
    model: str
    supports_structured_output: bool = True
    input_cost_per_1k_usd: Decimal = Field(default=Decimal("0"), ge=0)
    output_cost_per_1k_usd: Decimal = Field(default=Decimal("0"), ge=0)
    max_context_tokens: int = Field(default=8192, gt=0)


class ProviderHealth(BaseModel):
    """Health and circuit-breaker status for a provider."""

    provider: str
    model: str
    healthy: bool
    latency_ms: int = Field(default=0, ge=0)
    circuit_state: CircuitState = CircuitState.CLOSED
    detail: str = "ok"


class LLMRequest(BaseModel):
    """Normalized request passed to any LLM provider."""

    prompt: str = Field(min_length=1)
    system_prompt: str = ""
    task_category: TaskCategory = TaskCategory.RESPONSE_GENERATION
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, gt=0, le=8192)
    timeout_seconds: float = Field(default=20.0, gt=0.0, le=120.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Normalized response returned by every LLM provider and ModelRouter."""

    provider: str
    model: str
    content: str = ""
    structured_output: dict[str, Any] | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    estimated_cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    finish_reason: str = "stop"
    error: str | None = None
    is_fallback: bool = False


class BenchmarkObservation(BaseModel):
    """Measured quality, latency, and cost metrics used to inform routing decisions."""

    provider: str
    model: str
    task_category: TaskCategory
    measured_quality_score: float = Field(ge=0.0, le=1.0)
    measured_latency_ms: int = Field(ge=0)
    measured_cost_per_call_usd: Decimal = Field(ge=0)
    sample_count: int = Field(default=1, ge=1)


class RoutingDecision(BaseModel):
    """Audit record explaining why the router selected a candidate chain."""

    task_category: TaskCategory
    selected_provider: str
    selected_model: str
    candidate_order: list[str]
    reason: str
    fallback_used: bool = False
    attempts: int = 1
