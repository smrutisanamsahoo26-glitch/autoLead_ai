"""AutoGuard AI security and guardrails package."""

from ai.security.input_guard import (
    InputScreeningResult,
    sanitize_retrieved_document,
    screen_customer_input,
    wrap_untrusted_content,
)
from ai.security.output_guard import OutputValidationResult, validate_generated_output
from ai.security.pii import detect_and_mask_pii
from ai.security.tool_registry import (
    RiskClassification,
    ToolDefinition,
    ToolRegistry,
    ToolSecurityError,
    ToolTimeoutError,
)

__all__ = [
    "InputScreeningResult",
    "OutputValidationResult",
    "RiskClassification",
    "ToolDefinition",
    "ToolRegistry",
    "ToolSecurityError",
    "ToolTimeoutError",
    "detect_and_mask_pii",
    "sanitize_retrieved_document",
    "screen_customer_input",
    "validate_generated_output",
    "wrap_untrusted_content",
]
