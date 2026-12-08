"""PII and secret detection and masking utilities."""

import re

PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "secret_key",
        re.compile(r"(?i)(?:sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|bearer\s+[A-Za-z0-9._-]+)"),
        "[REDACTED_SECRET]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(r"(?<!\d)(?:\+?\d{1,3}[-.\s]?)?(?:\d{10}|\d{3}[-.\s]\d{3}[-.\s]\d{4})(?!\d)"),
        "[REDACTED_PHONE]",
    ),
    (
        "gov_id",
        re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{4}\s\d{4}\s\d{4}\b"),
        "[REDACTED_ID]",
    ),
]


def detect_and_mask_pii(text: str) -> tuple[str, list[str]]:
    """Mask PII and secrets in text and return (masked_text, detected_types)."""
    masked = text
    detected: list[str] = []
    for label, pattern, replacement in PII_PATTERNS:
        if pattern.search(masked):
            detected.append(label)
            masked = pattern.sub(replacement, masked)
    return masked, detected
