"""High-level service facade for executing routed LLM calls and managing benchmarks."""

from ai.providers.base import BaseLLMProvider, SchemaT
from ai.providers.gemini import GeminiLLMProvider
from ai.providers.openai import OpenAILLMProvider
from ai.routing.policies import BenchmarkRegistry, CircuitBreaker, RoutingPolicy
from ai.routing.router import ModelRouter
from ai.schemas.common import (
    BenchmarkObservation,
    LLMRequest,
    LLMResponse,
    ProviderHealth,
    RoutingDecision,
    TaskCategory,
)


class ModelIntelligenceService:
    """Facade wrapping ModelRouter, providers, and benchmark observations."""

    def __init__(
        self,
        *,
        providers: dict[str, BaseLLMProvider] | None = None,
        policies: dict[TaskCategory, RoutingPolicy] | None = None,
        benchmarks: BenchmarkRegistry | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        sleep_fn: object = None,
    ) -> None:
        resolved_providers = providers or {
            "gemini": GeminiLLMProvider(),
            "openai": OpenAILLMProvider(),
        }
        self.benchmarks = benchmarks or BenchmarkRegistry()
        self.router = ModelRouter(
            providers=resolved_providers,
            policies=policies,
            benchmarks=self.benchmarks,
            circuit_breaker=circuit_breaker,
            sleep_fn=sleep_fn,
        )

    def execute_text(self, request: LLMRequest) -> tuple[LLMResponse, RoutingDecision]:
        """Route and execute a text-generation request."""
        return self.router.route(request)

    def execute_structured(
        self, request: LLMRequest, schema: type[SchemaT]
    ) -> tuple[LLMResponse, RoutingDecision]:
        """Route and execute a schema-validated structured-output request."""
        return self.router.route(request, schema=schema)

    def record_benchmark(self, observation: BenchmarkObservation) -> None:
        """Record an empirical benchmark measurement for routing."""
        self.benchmarks.record_observation(observation)

    def get_health_report(self) -> list[ProviderHealth]:
        """Return health & circuit-breaker status across all providers."""
        return self.router.get_health_status()
