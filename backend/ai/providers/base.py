"""Base provider interface, shared cost/token tracking, and provider exceptions."""

from abc import ABC, abstractmethod
from decimal import Decimal
import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ai.schemas.common import LLMRequest, LLMResponse, ModelInfo, ProviderHealth, TokenUsage

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class ProviderError(Exception):
    """Base error raised by LLM provider adapters."""


class ProviderNotConfiguredError(ProviderError):
    """Raised when required provider credentials/configuration are missing."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request exceeds its timeout budget."""


class ProviderRateLimitError(ProviderError):
    """Raised when a provider returns HTTP 429 or rate-limit throttling."""


class InvalidStructuredOutputError(ProviderError):
    """Raised when provider output fails JSON parsing or Pydantic schema validation."""


class BaseLLMProvider(ABC):
    """Abstract interface that all LLM provider adapters must implement."""

    provider_name: str = "base"

    def __init__(self, model_info: ModelInfo) -> None:
        self._model_info = model_info
        self._usage = TokenUsage()

    def get_model_info(self) -> ModelInfo:
        """Return static capability and pricing metadata for this model."""
        return self._model_info

    def get_token_usage(self) -> TokenUsage:
        """Return cumulative token usage recorded by this provider instance."""
        return self._usage.model_copy()

    def record_usage(self, input_tokens: int, output_tokens: int) -> Decimal:
        """Accumulate token usage and compute estimated USD cost."""
        self._usage.input_tokens += max(0, input_tokens)
        self._usage.output_tokens += max(0, output_tokens)
        return self.estimate_cost(input_tokens, output_tokens)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        """Calculate estimated USD cost from per-1k token rates."""
        in_cost = (Decimal(max(0, input_tokens)) / Decimal(1000)) * self._model_info.input_cost_per_1k_usd
        out_cost = (Decimal(max(0, output_tokens)) / Decimal(1000)) * self._model_info.output_cost_per_1k_usd
        return (in_cost + out_cost).quantize(Decimal("0.000001"))

    @staticmethod
    def validate_structured_payload(raw_text: str, schema: type[SchemaT]) -> SchemaT:
        """Parse JSON text and validate against a Pydantic schema."""
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3:
                cleaned = "\n".join(lines[1:-1]).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise InvalidStructuredOutputError(f"Invalid JSON from provider: {exc}") from exc

        try:
            return schema.model_validate(parsed)
        except ValidationError as exc:
            raise InvalidStructuredOutputError(f"Schema validation failed: {exc}") from exc

    @abstractmethod
    def generate_text(self, request: LLMRequest) -> LLMResponse:
        """Generate a plain-text completion."""

    @abstractmethod
    def generate_structured(self, request: LLMRequest, schema: type[SchemaT]) -> LLMResponse:
        """Generate a JSON completion validated against `schema`."""

    @abstractmethod
    def health_check(self) -> ProviderHealth:
        """Check whether the provider is configured and reachable."""
