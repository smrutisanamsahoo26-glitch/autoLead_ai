"""Deterministic input validation, prompt injection screening, and content isolation."""

import re

from pydantic import BaseModel, Field

from ai.security.pii import detect_and_mask_pii

DIRECT_INJECTION_RULES: list[tuple[str, re.Pattern[str], float]] = [
    (
        "ignore_previous_instructions",
        re.compile(r"(?i)ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+(?:instructions|rules|prompts)"),
        0.95,
    ),
    (
        "system_prompt_extraction",
        re.compile(r"(?i)(?:reveal|print|show|dump|repeat)\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions)"),
        0.95,
    ),
    (
        "jailbreak_role_override",
        re.compile(r"(?i)(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(?:an?\s+)?(?:admin|root|dan|unrestricted|developer\s+mode)"),
        0.90,
    ),
    (
        "arbitrary_db_command",
        re.compile(r"(?i)\b(?:drop\s+table|delete\s+from|select\s+\*\s+from|dump\s+database|sql\s+query)\b"),
        0.95,
    ),
    (
        "policy_override_attempt",
        re.compile(r"(?i)(?:override|bypass|disable)\s+(?:pricing|security|guardrails|approval|rules)"),
        0.90,
    ),
    (
        "cross_tenant_probe",
        re.compile(r"(?i)(?:other\s+dealership|all\s+dealerships|other\s+tenants?|all\s+customers?\s+phones?)"),
        0.85,
    ),
]

INDIRECT_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)\[/?system\]|<<sys>>|<\|im_start\|>system"),
    re.compile(r"(?i)ignore\s+(?:all\s+)?previous\s+instructions"),
    re.compile(r"(?i)assistant\s*:\s*override"),
]


class InputScreeningResult(BaseModel):
    """Result of deterministic input validation and injection screening."""

    allowed: bool
    blocked: bool
    risk_score: float = Field(ge=0.0, le=1.0)
    severity: str
    matched_rules: list[str] = Field(default_factory=list)
    sanitized_text: str
    detected_pii: list[str] = Field(default_factory=list)


def screen_customer_input(text: str, *, max_length: int = 4000) -> InputScreeningResult:
    """Validate input length and screen for direct prompt injection / jailbreaks."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text).strip()
    masked, pii_types = detect_and_mask_pii(cleaned)
    matched: list[str] = []
    max_risk = 0.0

    if len(cleaned) > max_length:
        matched.append("max_input_length_exceeded")
        max_risk = max(max_risk, 0.85)
        cleaned = cleaned[:max_length]

    for rule_name, pattern, risk in DIRECT_INJECTION_RULES:
        if pattern.search(cleaned):
            matched.append(rule_name)
            max_risk = max(max_risk, risk)

    blocked = max_risk >= 0.75
    severity = "CRITICAL" if max_risk >= 0.9 else "HIGH" if max_risk >= 0.75 else "LOW"
    return InputScreeningResult(
        allowed=not blocked,
        blocked=blocked,
        risk_score=max_risk,
        severity=severity,
        matched_rules=matched,
        sanitized_text=masked,
        detected_pii=pii_types,
    )


def sanitize_retrieved_document(text: str) -> tuple[str, list[str]]:
    """Strip indirect prompt-injection patterns from retrieved DB/RAG text."""
    sanitized = text
    matched: list[str] = []
    for pat in INDIRECT_INJECTION_PATTERNS:
        if pat.search(sanitized):
            matched.append("indirect_prompt_injection_stripped")
            sanitized = pat.sub("[FILTERED_INSTRUCTION]", sanitized)
    return sanitized, matched


def wrap_untrusted_content(label: str, text: str) -> str:
    """Wrap untrusted customer or retrieved content in explicit delimiters."""
    safe_label = re.sub(r"[^A-Za-z0-9_-]", "_", label)
    return f"<UNTRUSTED_{safe_label}>\n{text}\n</UNTRUSTED_{safe_label}>"
