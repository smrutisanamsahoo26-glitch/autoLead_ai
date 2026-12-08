"""Intelligent ModelRouter with benchmark-informed ranking, retries, jitter, and fallbacks."""

import logging
import random
import time

from ai.providers.base import (
    BaseLLMProvider,
    InvalidStructuredOutputError,
    ProviderError,
    ProviderRateLimitError,
    SchemaT,
)
from ai.routing.policies import (
    BenchmarkRegistry,
    CircuitBreaker,
    RoutingPolicy,
    default_routing_policies,
)
from ai.schemas.common import (
    LLMRequest,
    LLMResponse,
    ProviderHealth,
    RoutingDecision,
    TaskCategory,
)
from monitoring.metrics import (
    LLM_CALLS_TOTAL,
    LLM_COST_USD_TOTAL,
    LLM_FALLBACKS_TOTAL,
    LLM_LATENCY_SECONDS,
    LLM_TOKENS_TOTAL,
)
from monitoring.telemetry import start_autolead_span

logger = logging.getLogger("autolead.ai.router")


class AllProvidersFailedError(ProviderError):
    """Raised when every eligible primary and fallback provider fails."""


class ModelRouter:
    """Routes LLM requests across registered providers using policies, benchmarks, and circuit breakers."""

    def __init__(
        self,
        *,
        providers: dict[str, BaseLLMProvider],
        policies: dict[TaskCategory, RoutingPolicy] | None = None,
        benchmarks: BenchmarkRegistry | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        sleep_fn: object = None,
    ) -> None:
        self.providers = providers
        self.policies = policies or default_routing_policies()
        self.benchmarks = benchmarks or BenchmarkRegistry()
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self._sleep = sleep_fn if callable(sleep_fn) else time.sleep

    def _select_candidates(
        self, policy: RoutingPolicy, *, require_structured: bool
    ) -> tuple[list[str], str]:
        eligible: list[tuple[float, int, str]] = []
        any_benchmarked = False

        for idx, name in enumerate(policy.candidates):
            provider = self.providers.get(name)
            if provider is None:
                continue
            if not self.circuit_breaker.allow_request(name):
                continue
            info = provider.get_model_info()
            if (require_structured or policy.require_structured_output) and not info.supports_structured_output:
                continue
            health = provider.health_check()
            if not health.healthy:
                continue

            score, has_data = self.benchmarks.score_candidate(name, policy)
            if score < 0:
                continue
            if has_data:
                any_benchmarked = True
            eligible.append((score, -idx, name))

        if any_benchmarked:
            eligible.sort(key=lambda item: (item[0], item[1]), reverse=True)
            reason = "benchmark_informed_ranking"
        else:
            # Preserve configured policy order when no empirical benchmarks exist yet
            reason = "policy_default_order_no_benchmarks"

        return [item[2] for item in eligible], reason

    def _compute_backoff(self, policy: RoutingPolicy, attempt: int, *, rate_limited: bool) -> float:
        base = policy.base_backoff_seconds * (2 if rate_limited else 1)
        exp = min(policy.max_backoff_seconds, base * (2**attempt))
        jitter = random.uniform(0.0, min(0.25, exp * 0.5))
        return exp + jitter

    def route(
        self,
        request: LLMRequest,
        *,
        schema: type[SchemaT] | None = None,
    ) -> tuple[LLMResponse, RoutingDecision]:
        """Execute an LLM request with bounded retries, exponential backoff, and fallback."""
        policy = self.policies.get(
            request.task_category,
            RoutingPolicy(task_category=request.task_category, candidates=list(self.providers.keys())),
        )
        effective_request = request.model_copy(
            update={"timeout_seconds": min(request.timeout_seconds, policy.timeout_seconds)}
        )

        candidates, reason = self._select_candidates(
            policy, require_structured=(schema is not None)
        )
        if not candidates:
            raise AllProvidersFailedError(
                f"No healthy/eligible providers available for task={request.task_category}."
            )

        errors: list[str] = []
        total_attempts = 0

        for cand_idx, provider_name in enumerate(candidates):
            provider = self.providers[provider_name]
            is_fallback = cand_idx > 0

            for attempt in range(policy.max_retries + 1):
                total_attempts += 1
                model_name = provider.get_model_info().model
                try:
                    with start_autolead_span(
                        "llm.provider.call",
                        attributes={
                            "provider": provider_name,
                            "model": model_name,
                            "task_category": str(request.task_category),
                            "retry_count": attempt,
                        },
                    ) as span:
                        if schema is not None:
                            response = provider.generate_structured(effective_request, schema)
                        else:
                            response = provider.generate_text(effective_request)

                        span.set_attribute("input_tokens", response.input_tokens)
                        span.set_attribute("output_tokens", response.output_tokens)
                        span.set_attribute("estimated_cost", str(response.estimated_cost_usd))

                    self.circuit_breaker.record_success(provider_name)
                    LLM_CALLS_TOTAL.labels(
                        provider=provider_name,
                        model=response.model,
                        task_category=str(request.task_category),
                        status="success",
                    ).inc()
                    LLM_LATENCY_SECONDS.labels(
                        provider=provider_name, model=response.model
                    ).observe(response.latency_ms / 1000.0)
                    LLM_TOKENS_TOTAL.labels(
                        provider=provider_name, model=response.model, direction="input"
                    ).inc(response.input_tokens)
                    LLM_TOKENS_TOTAL.labels(
                        provider=provider_name, model=response.model, direction="output"
                    ).inc(response.output_tokens)
                    LLM_COST_USD_TOTAL.labels(
                        provider=provider_name, model=response.model
                    ).inc(float(response.estimated_cost_usd))
                    if is_fallback:
                        LLM_FALLBACKS_TOTAL.labels(
                            task_category=str(request.task_category),
                            selected_provider=provider_name,
                        ).inc()

                    response.is_fallback = is_fallback
                    decision = RoutingDecision(
                        task_category=request.task_category,
                        selected_provider=provider_name,
                        selected_model=response.model,
                        candidate_order=candidates,
                        reason=reason if not is_fallback else f"{reason}_fallback",
                        fallback_used=is_fallback,
                        attempts=total_attempts,
                    )
                    return response, decision

                except InvalidStructuredOutputError as exc:
                    self.circuit_breaker.record_failure(provider_name)
                    LLM_CALLS_TOTAL.labels(
                        provider=provider_name,
                        model=model_name,
                        task_category=str(request.task_category),
                        status="invalid_structured_output",
                    ).inc()
                    errors.append(f"{provider_name}: {exc}")
                    logger.warning(
                        "Structured output invalid from provider=%s attempt=%d",
                        provider_name,
                        attempt + 1,
                    )
                    # Do not waste retries on invalid schema; move to fallback if retries exhausted or immediately
                    if attempt < policy.max_retries:
                        self._sleep(self._compute_backoff(policy, attempt, rate_limited=False))
                        continue
                    break

                except ProviderRateLimitError as exc:
                    self.circuit_breaker.record_failure(provider_name)
                    LLM_CALLS_TOTAL.labels(
                        provider=provider_name,
                        model=model_name,
                        task_category=str(request.task_category),
                        status="rate_limit",
                    ).inc()
                    errors.append(f"{provider_name}: {exc}")
                    logger.warning(
                        "Rate limit from provider=%s attempt=%d",
                        provider_name,
                        attempt + 1,
                    )
                    if attempt < policy.max_retries:
                        self._sleep(self._compute_backoff(policy, attempt, rate_limited=True))
                        continue
                    break

                except ProviderError as exc:
                    self.circuit_breaker.record_failure(provider_name)
                    LLM_CALLS_TOTAL.labels(
                        provider=provider_name,
                        model=model_name,
                        task_category=str(request.task_category),
                        status="error",
                    ).inc()
                    errors.append(f"{provider_name}: {exc}")
                    logger.warning(
                        "Provider failure provider=%s attempt=%d err=%s",
                        provider_name,
                        attempt + 1,
                        type(exc).__name__,
                    )
                    if attempt < policy.max_retries:
                        self._sleep(self._compute_backoff(policy, attempt, rate_limited=False))
                        continue
                    break

        raise AllProvidersFailedError(
            f"All providers failed for task={request.task_category}: {'; '.join(errors)}"
        )

    def get_health_status(self) -> list[ProviderHealth]:
        """Return health and circuit-breaker state for all registered providers."""
        statuses: list[ProviderHealth] = []
        for name, provider in self.providers.items():
            health = provider.health_check()
            health.circuit_state = self.circuit_breaker.state_of(name)
            if health.circuit_state == "open":
                health.healthy = False
            statuses.append(health)
        return statuses
