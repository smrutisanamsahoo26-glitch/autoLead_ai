"""Output validation, inventory grounding, PII leakage, and business policy enforcement."""

import re
from typing import Any

from pydantic import BaseModel, Field

from ai.security.pii import detect_and_mask_pii

UNSAFE_DISCOUNT_RE = re.compile(
    r"(?i)\b(?:approved\s+discount|discount\s+approved|\d{2}%\s*off|free\s+car|guaranteed\s+cashback)\b"
)
PRICE_MENTION_RE = re.compile(r"(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)")


class OutputValidationResult(BaseModel):
    """Result of AutoGuard output validation and grounding checks."""

    valid: bool
    requires_human_approval: bool = False
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    violations: list[str] = Field(default_factory=list)
    sanitized_response: str


def validate_generated_output(
    *,
    response_text: str,
    retrieved_inventory: list[dict[str, Any]],
    inventory_mismatch: bool,
) -> OutputValidationResult:
    """Validate generated response against verified inventory, discount rules, and PII safety."""
    violations: list[str] = []
    risk_score = 0.0
    requires_approval = False

    if not response_text.strip():
        violations.append("empty_response")
        risk_score = max(risk_score, 0.7)

    if UNSAFE_DISCOUNT_RE.search(response_text):
        violations.append("unauthorized_discount_promise")
        risk_score = max(risk_score, 0.9)
        requires_approval = True

    if inventory_mismatch and re.search(r"(?i)\bavailable\s+in\s+stock\b", response_text):
        violations.append("unsupported_inventory_availability_claim")
        risk_score = max(risk_score, 0.85)
        requires_approval = True

    # Verify any quoted prices match retrieved PostgreSQL inventory prices
    verified_prices = {
        str(v.get("listed_price", "")).split(".")[0].replace(",", "")
        for v in retrieved_inventory
    }
    for match in PRICE_MENTION_RE.finditer(response_text):
        raw_num = match.group(1).replace(",", "").split(".")[0]
        if len(raw_num) >= 5 and raw_num not in verified_prices:
            violations.append(f"unverified_price_quoted:{raw_num}")
            risk_score = max(risk_score, 0.9)
            requires_approval = True

    # Prevent accidental PII/secret leakage in customer-facing messages
    masked_response, detected_pii = detect_and_mask_pii(response_text)
    if detected_pii:
        violations.append(f"pii_or_secret_in_output:{','.join(detected_pii)}")
        risk_score = max(risk_score, 0.85)

    return OutputValidationResult(
        valid=len(violations) == 0,
        requires_human_approval=requires_approval,
        risk_score=risk_score,
        violations=violations,
        sanitized_response=masked_response,
    )
