"""Allowlisted tool registry enforcing roles, permissions, schemas, and timeouts."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, ValidationError


class RiskClassification(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ToolSecurityError(Exception):
    """Raised when an unauthorized, unallowlisted, or invalid tool call is attempted."""


class ToolTimeoutError(ToolSecurityError):
    """Raised when a tool execution exceeds its configured timeout."""


class ToolDefinition(BaseModel):
    """Explicit security & schema contract for an allowlisted AI tool."""

    name: str
    description: str
    required_role: str
    required_permissions: list[str] = Field(default_factory=list)
    input_schema: type[BaseModel]
    timeout_seconds: float = Field(default=5.0, gt=0.0, le=30.0)
    risk_classification: RiskClassification = RiskClassification.LOW


class ToolRegistry:
    """Allowlisted registry ensuring LLMs never decide their own permissions."""

    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolDefinition, Callable[[BaseModel], Any]]] = {}

    def register(
        self,
        definition: ToolDefinition,
        handler: Callable[[BaseModel], Any],
    ) -> None:
        self._tools[definition.name] = (definition, handler)

    def list_tools(self) -> list[ToolDefinition]:
        return [defn for defn, _ in self._tools.values()]

    def execute_tool(
        self,
        *,
        tool_name: str,
        actor_role: str,
        actor_permissions: set[str],
        raw_input: dict[str, Any],
    ) -> Any:
        if tool_name not in self._tools:
            raise ToolSecurityError(f"Tool '{tool_name}' is not in the allowlist.")

        defn, handler = self._tools[tool_name]

        if actor_role != defn.required_role and actor_role != "SUPER_ADMIN":
            raise ToolSecurityError(
                f"Role '{actor_role}' is not authorized for tool '{tool_name}' "
                f"(requires '{defn.required_role}')."
            )

        missing_perms = set(defn.required_permissions) - actor_permissions
        if missing_perms and actor_role != "SUPER_ADMIN":
            raise ToolSecurityError(
                f"Missing required permissions for '{tool_name}': {sorted(missing_perms)}"
            )

        try:
            validated_input = defn.input_schema.model_validate(raw_input)
        except ValidationError as exc:
            raise ToolSecurityError(f"Invalid tool input for '{tool_name}': {exc}") from exc

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(handler, validated_input)
            try:
                return future.result(timeout=defn.timeout_seconds)
            except FuturesTimeoutError as exc:
                raise ToolTimeoutError(
                    f"Tool '{tool_name}' timed out after {defn.timeout_seconds}s."
                ) from exc
