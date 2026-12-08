"""Deterministic fake LLM provider for offline unit and integration tests."""

from decimal import Decimal
import json
from typing import Any, Literal

from ai.providers.base import (
    BaseLLMProvider,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    SchemaT,
)
from ai.schemas.common import LLMRequest, LLMResponse, ModelInfo, ProviderHealth

FailureMode = Literal["none", "timeout", "rate_limit", "error", "invalid_json"]


class FakeLLMProvider(BaseLLMProvider):
    """Offline deterministic provider (never used for real LLM inference)."""

    provider_name = "fake"

    def __init__(
        self,
        *,
        provider: str = "fake",
        model: str = "fake-deterministic-v1",
        text_response: str = "Deterministic fake response.",
        structured_response: dict[str, Any] | None = None,
        failure_mode: FailureMode = "none",
        fail_first_n: int | None = None,
        latency_ms: int = 25,
        input_cost_per_1k_usd: Decimal = Decimal("0.0005"),
        output_cost_per_1k_usd: Decimal = Decimal("0.0015"),
        supports_structured_output: bool = True,
        healthy: bool = True,
    ) -> None:
        self.provider_name = provider
        super().__init__(
            ModelInfo(
                provider=provider,
                model=model,
                supports_structured_output=supports_structured_output,
                input_cost_per_1k_usd=input_cost_per_1k_usd,
                output_cost_per_1k_usd=output_cost_per_1k_usd,
            )
        )
        self.text_response = text_response
        self.structured_response = structured_response or {}
        self.failure_mode = failure_mode
        self.fail_first_n = fail_first_n
        self.latency_ms = latency_ms
        self.healthy = healthy
        self.call_count = 0

    def _maybe_fail(self) -> None:
        self.call_count += 1
        should_fail = self.failure_mode != "none" and (
            self.fail_first_n is None or self.call_count <= self.fail_first_n
        )
        if not should_fail:
            return
        if self.failure_mode == "timeout":
            raise ProviderTimeoutError(f"{self.provider_name} timed out")
        if self.failure_mode == "rate_limit":
            raise ProviderRateLimitError(f"{self.provider_name} rate limited (429)")
        if self.failure_mode == "error":
            raise ProviderError(f"{self.provider_name} internal error (500)")

    def generate_text(self, request: LLMRequest) -> LLMResponse:
        self._maybe_fail()
        in_tokens = max(1, len(request.prompt.split()) * 2)
        out_tokens = max(1, len(self.text_response.split()) * 2)
        cost = self.record_usage(in_tokens, out_tokens)
        return LLMResponse(
            provider=self._model_info.provider,
            model=self._model_info.model,
            content=self.text_response,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            latency_ms=self.latency_ms,
            estimated_cost_usd=cost,
            finish_reason="stop",
        )

    def generate_structured(self, request: LLMRequest, schema: type[SchemaT]) -> LLMResponse:
        self._maybe_fail()
        raw_json = (
            "{not-valid-json"
            if self.failure_mode == "invalid_json"
            else json.dumps(self.structured_response)
        )
        validated = self.validate_structured_payload(raw_json, schema)
        in_tokens = max(1, len(request.prompt.split()) * 2)
        out_tokens = max(1, len(raw_json.split()) * 2)
        cost = self.record_usage(in_tokens, out_tokens)
        return LLMResponse(
            provider=self._model_info.provider,
            model=self._model_info.model,
            content=raw_json,
            structured_output=validated.model_dump(mode="json"),
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            latency_ms=self.latency_ms,
            estimated_cost_usd=cost,
            finish_reason="stop",
        )

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self._model_info.provider,
            model=self._model_info.model,
            healthy=self.healthy,
            latency_ms=self.latency_ms,
            detail="ok" if self.healthy else "simulated unhealthy",
        )
