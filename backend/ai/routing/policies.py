"""Routing policies, empirical benchmark registry, and circuit breaker."""

from decimal import Decimal
import time

from pydantic import BaseModel, Field

from ai.schemas.common import BenchmarkObservation, CircuitState, TaskCategory


class RoutingPolicy(BaseModel):
    """Configurable routing, retry, timeout, and quality/cost policy for a task category."""

    task_category: TaskCategory
    candidates: list[str] = Field(default_factory=lambda: ["gemini", "openai"])
    require_structured_output: bool = False
    min_quality_score: float = Field(default=0.0, ge=0.0, le=1.0)
    max_latency_ms: int | None = Field(default=None, gt=0)
    max_cost_usd: Decimal | None = Field(default=None, ge=0)
    timeout_seconds: float = Field(default=20.0, gt=0.0, le=120.0)
    max_retries: int = Field(default=2, ge=0, le=3)
    base_backoff_seconds: float = Field(default=0.2, ge=0.0)
    max_backoff_seconds: float = Field(default=2.0, ge=0.0)
    quality_weight: float = Field(default=0.5, ge=0.0)
    latency_weight: float = Field(default=0.25, ge=0.0)
    cost_weight: float = Field(default=0.25, ge=0.0)


class BenchmarkRegistry:
    """Stores empirical benchmark observations to inform model routing decisions."""

    def __init__(self) -> None:
        self._observations: dict[tuple[str, TaskCategory], BenchmarkObservation] = {}

    def record_observation(self, observation: BenchmarkObservation) -> None:
        """Store or update measured quality, latency, and cost for a provider & task."""
        self._observations[(observation.provider, observation.task_category)] = observation

    def get_observation(
        self, provider: str, task_category: TaskCategory
    ) -> BenchmarkObservation | None:
        return self._observations.get((provider, task_category))

    def score_candidate(
        self,
        provider: str,
        policy: RoutingPolicy,
    ) -> tuple[float, bool]:
        """Compute composite utility score from measured observations (returns (score, has_data))."""
        obs = self.get_observation(provider, policy.task_category)
        if obs is None:
            return 0.0, False

        if obs.measured_quality_score < policy.min_quality_score:
            return -1.0, True
        if policy.max_latency_ms is not None and obs.measured_latency_ms > policy.max_latency_ms:
            return -1.0, True
        if policy.max_cost_usd is not None and obs.measured_cost_per_call_usd > policy.max_cost_usd:
            return -1.0, True

        # Higher quality is better; lower latency & cost are better.
        latency_score = 1.0 / (1.0 + (obs.measured_latency_ms / 1000.0))
        cost_score = 1.0 / (1.0 + float(obs.measured_cost_per_call_usd) * 100.0)
        composite = (
            policy.quality_weight * obs.measured_quality_score
            + policy.latency_weight * latency_score
            + policy.cost_weight * cost_score
        )
        return composite, True


class CircuitBreaker:
    """Per-provider circuit breaker preventing cascading failures."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 30.0) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = max(1.0, cooldown_seconds)
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._state: dict[str, CircuitState] = {}

    def state_of(self, key: str) -> CircuitState:
        state = self._state.get(key, CircuitState.CLOSED)
        if state == CircuitState.OPEN:
            elapsed = time.monotonic() - self._opened_at.get(key, 0.0)
            if elapsed >= self.cooldown_seconds:
                self._state[key] = CircuitState.HALF_OPEN
                return CircuitState.HALF_OPEN
        return state

    def allow_request(self, key: str) -> bool:
        return self.state_of(key) != CircuitState.OPEN

    def record_success(self, key: str) -> None:
        self._failures[key] = 0
        self._state[key] = CircuitState.CLOSED
        self._opened_at.pop(key, None)

    def record_failure(self, key: str) -> None:
        count = self._failures.get(key, 0) + 1
        self._failures[key] = count
        if count >= self.failure_threshold:
            self._state[key] = CircuitState.OPEN
            self._opened_at[key] = time.monotonic()


def default_routing_policies() -> dict[TaskCategory, RoutingPolicy]:
    """Return default routing policies for all six task categories."""
    return {
        TaskCategory.LANGUAGE_DETECTION: RoutingPolicy(
            task_category=TaskCategory.LANGUAGE_DETECTION,
            candidates=["gemini", "openai"],
            require_structured_output=True,
            timeout_seconds=10.0,
            max_retries=2,
        ),
        TaskCategory.INTENT_CLASSIFICATION: RoutingPolicy(
            task_category=TaskCategory.INTENT_CLASSIFICATION,
            candidates=["gemini", "openai"],
            require_structured_output=True,
            timeout_seconds=12.0,
            max_retries=2,
        ),
        TaskCategory.LEAD_EXTRACTION: RoutingPolicy(
            task_category=TaskCategory.LEAD_EXTRACTION,
            candidates=["gemini", "openai"],
            require_structured_output=True,
            timeout_seconds=15.0,
            max_retries=2,
        ),
        TaskCategory.RESPONSE_GENERATION: RoutingPolicy(
            task_category=TaskCategory.RESPONSE_GENERATION,
            candidates=["gemini", "openai"],
            require_structured_output=False,
            timeout_seconds=25.0,
            max_retries=2,
        ),
        TaskCategory.COMPLEX_REASONING: RoutingPolicy(
            task_category=TaskCategory.COMPLEX_REASONING,
            candidates=["openai", "gemini"],
            require_structured_output=True,
            timeout_seconds=30.0,
            max_retries=2,
        ),
        TaskCategory.OUTPUT_VALIDATION: RoutingPolicy(
            task_category=TaskCategory.OUTPUT_VALIDATION,
            candidates=["gemini", "openai"],
            require_structured_output=True,
            timeout_seconds=10.0,
            max_retries=1,
        ),
    }
