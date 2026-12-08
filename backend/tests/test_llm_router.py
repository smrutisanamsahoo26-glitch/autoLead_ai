"""Tests for LLM providers, ModelRouter, circuit breaker, benchmarks, and cost tracking."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import httpx
from pydantic import BaseModel
import pytest

from ai.providers.base import ProviderNotConfiguredError, ProviderRateLimitError, ProviderTimeoutError
from ai.providers.fake import FakeLLMProvider
from ai.providers.gemini import GeminiLLMProvider
from ai.providers.openai import OpenAILLMProvider
from ai.routing.policies import BenchmarkRegistry, CircuitBreaker, RoutingPolicy
from ai.routing.router import AllProvidersFailedError, ModelRouter
from ai.schemas.common import (
    BenchmarkObservation,
    CircuitState,
    LLMRequest,
    TaskCategory,
)
from ai.services.llm_service import ModelIntelligenceService


class IntentSchema(BaseModel):
    intent: str
    confidence: float


def test_fake_provider_text_structured_and_cost_calculation() -> None:
    provider = FakeLLMProvider(
        provider="fake_primary",
        model="fake-v1",
        text_response="Hello dealership",
        structured_response={"intent": "inquiry", "confidence": 0.92},
        input_cost_per_1k_usd=Decimal("0.0020"),
        output_cost_per_1k_usd=Decimal("0.0060"),
    )
    req = LLMRequest(prompt="I want an SUV under 15 lakh", task_category=TaskCategory.INTENT_CLASSIFICATION)

    text_resp = provider.generate_text(req)
    assert text_resp.content == "Hello dealership"
    assert text_resp.provider == "fake_primary"

    struct_resp = provider.generate_structured(req, IntentSchema)
    assert struct_resp.structured_output == {"intent": "inquiry", "confidence": 0.92}

    usage = provider.get_token_usage()
    assert usage.total_tokens == (
        text_resp.input_tokens
        + text_resp.output_tokens
        + struct_resp.input_tokens
        + struct_resp.output_tokens
    )
    # Verify exact Decimal cost math
    expected_cost = provider.estimate_cost(struct_resp.input_tokens, struct_resp.output_tokens)
    assert struct_resp.estimated_cost_usd == expected_cost
    assert provider.health_check().healthy is True


def test_router_bounded_retries_and_fallback_on_error_timeout_rate_limit() -> None:
    sleep_calls: list[float] = []

    for mode in ("error", "timeout", "rate_limit", "invalid_json"):
        primary = FakeLLMProvider(
            provider="gemini",
            model="gemini-test",
            failure_mode=mode,  # type: ignore[arg-type]
        )
        fallback = FakeLLMProvider(
            provider="openai",
            model="openai-test",
            structured_response={"intent": "test_drive", "confidence": 0.88},
        )
        policy = RoutingPolicy(
            task_category=TaskCategory.INTENT_CLASSIFICATION,
            candidates=["gemini", "openai"],
            require_structured_output=True,
            max_retries=1,
            base_backoff_seconds=0.1,
        )
        router = ModelRouter(
            providers={"gemini": primary, "openai": fallback},
            policies={TaskCategory.INTENT_CLASSIFICATION: policy},
            sleep_fn=sleep_calls.append,
        )
        req = LLMRequest(prompt="Test drive?", task_category=TaskCategory.INTENT_CLASSIFICATION)
        resp, decision = router.route(req, schema=IntentSchema)

        assert primary.call_count == 2  # 1 initial + 1 bounded retry
        assert fallback.call_count == 1
        assert resp.provider == "openai"
        assert resp.is_fallback is True
        assert decision.fallback_used is True
        assert decision.attempts == 3


def test_router_raises_when_all_providers_fail() -> None:
    p1 = FakeLLMProvider(provider="gemini", failure_mode="error")
    p2 = FakeLLMProvider(provider="openai", failure_mode="timeout")
    policy = RoutingPolicy(
        task_category=TaskCategory.RESPONSE_GENERATION,
        candidates=["gemini", "openai"],
        max_retries=0,
    )
    router = ModelRouter(
        providers={"gemini": p1, "openai": p2},
        policies={TaskCategory.RESPONSE_GENERATION: policy},
        sleep_fn=lambda _: None,
    )
    with pytest.raises(AllProvidersFailedError):
        router.route(LLMRequest(prompt="Hi", task_category=TaskCategory.RESPONSE_GENERATION))


def test_circuit_breaker_opens_and_skips_unhealthy_provider() -> None:
    p1 = FakeLLMProvider(provider="gemini", failure_mode="error")
    p2 = FakeLLMProvider(provider="openai", text_response="Fallback OK")
    cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=60.0)
    policy = RoutingPolicy(
        task_category=TaskCategory.RESPONSE_GENERATION,
        candidates=["gemini", "openai"],
        max_retries=1,
        base_backoff_seconds=0.0,
    )
    router = ModelRouter(
        providers={"gemini": p1, "openai": p2},
        policies={TaskCategory.RESPONSE_GENERATION: policy},
        circuit_breaker=cb,
        sleep_fn=lambda _: None,
    )

    # First call fails p1 twice -> trips circuit breaker, succeeds on p2
    resp1, _ = router.route(LLMRequest(prompt="Hi", task_category=TaskCategory.RESPONSE_GENERATION))
    assert resp1.provider == "openai"
    assert cb.state_of("gemini") == CircuitState.OPEN

    # Second call skips p1 completely without calling it again
    prev_calls = p1.call_count
    resp2, decision2 = router.route(
        LLMRequest(prompt="Hi again", task_category=TaskCategory.RESPONSE_GENERATION)
    )
    assert p1.call_count == prev_calls
    assert resp2.provider == "openai"
    assert decision2.selected_provider == "openai"

    health = {h.provider: h for h in router.get_health_status()}
    assert health["gemini"].healthy is False
    assert health["gemini"].circuit_state == CircuitState.OPEN


def test_benchmark_informed_routing_and_structured_capability_filtering() -> None:
    no_struct = FakeLLMProvider(
        provider="legacy",
        supports_structured_output=False,
        text_response="Legacy",
    )
    gemini = FakeLLMProvider(
        provider="gemini",
        model="gemini-fast",
        structured_response={"intent": "inquiry", "confidence": 0.85},
    )
    openai = FakeLLMProvider(
        provider="openai",
        model="openai-accurate",
        structured_response={"intent": "inquiry", "confidence": 0.95},
    )

    benchmarks = BenchmarkRegistry()
    # Empirical measurements show openai has higher quality & lower latency for COMPLEX_REASONING
    benchmarks.record_observation(
        BenchmarkObservation(
            provider="gemini",
            model="gemini-fast",
            task_category=TaskCategory.COMPLEX_REASONING,
            measured_quality_score=0.72,
            measured_latency_ms=900,
            measured_cost_per_call_usd=Decimal("0.0010"),
        )
    )
    benchmarks.record_observation(
        BenchmarkObservation(
            provider="openai",
            model="openai-accurate",
            task_category=TaskCategory.COMPLEX_REASONING,
            measured_quality_score=0.94,
            measured_latency_ms=650,
            measured_cost_per_call_usd=Decimal("0.0020"),
        )
    )

    policy = RoutingPolicy(
        task_category=TaskCategory.COMPLEX_REASONING,
        candidates=["legacy", "gemini", "openai"],
        require_structured_output=True,
        min_quality_score=0.80,
    )
    service = ModelIntelligenceService(
        providers={"legacy": no_struct, "gemini": gemini, "openai": openai},
        policies={TaskCategory.COMPLEX_REASONING: policy},
        benchmarks=benchmarks,
        sleep_fn=lambda _: None,
    )

    resp, decision = service.execute_structured(
        LLMRequest(prompt="Compare Creta vs Seltos", task_category=TaskCategory.COMPLEX_REASONING),
        IntentSchema,
    )
    # "legacy" excluded (no structured output), "gemini" excluded (quality < 0.80)
    assert decision.candidate_order == ["openai"]
    assert decision.reason == "benchmark_informed_ranking"
    assert resp.provider == "openai"


def test_real_provider_adapters_http_contracts_and_no_key_leakage() -> None:
    # Unconfigured providers report unhealthy and raise ProviderNotConfiguredError
    unconf_gem = GeminiLLMProvider(api_key="")
    unconf_oai = OpenAILLMProvider(api_key="")
    assert unconf_gem.health_check().healthy is False
    assert unconf_oai.health_check().healthy is False
    with pytest.raises(ProviderNotConfiguredError):
        unconf_gem.generate_text(LLMRequest(prompt="Hi"))
    with pytest.raises(ProviderNotConfiguredError):
        unconf_oai.generate_text(LLMRequest(prompt="Hi"))

    # Configured OpenAI adapter with mocked HTTP 200 & 429 & timeout
    oai = OpenAILLMProvider(api_key="sk-secret-do-not-leak-123456", model="gpt-4o-mini")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": '{"intent": "inquiry", "confidence": 0.9}'}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 10},
    }
    with patch("ai.providers.openai.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_resp
        res = oai.generate_structured(LLMRequest(prompt="Need car"), IntentSchema)
        assert res.structured_output == {"intent": "inquiry", "confidence": 0.9}
        assert res.input_tokens == 20
        assert res.output_tokens == 10

    # Rate limit 429 mapping
    mock_429 = MagicMock(status_code=429)
    with patch("ai.providers.gemini.httpx.Client") as mock_gem_client:
        mock_gem_client.return_value.__enter__.return_value.post.return_value = mock_429
        gem = GeminiLLMProvider(api_key="AIzaSecretDoNotLeak1234567890")
        with pytest.raises(ProviderRateLimitError) as exc_info:
            gem.generate_text(LLMRequest(prompt="Hi"))
        assert "AIzaSecretDoNotLeak" not in str(exc_info.value)

    # Timeout mapping
    with patch("ai.providers.openai.httpx.Client") as mock_oai_timeout:
        mock_oai_timeout.return_value.__enter__.return_value.post.side_effect = (
            httpx.ReadTimeout("timeout")
        )
        with pytest.raises(ProviderTimeoutError):
            oai.generate_text(LLMRequest(prompt="Hi"))
