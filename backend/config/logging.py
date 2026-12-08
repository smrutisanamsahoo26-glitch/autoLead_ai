"""Structured JSON logging with trace correlation and PII/secret redaction."""

import contextvars
import logging
import re

_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="-")

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[-.\s]?)?(?:\d{10}|\d{3}[-.\s]\d{3}[-.\s]\d{4})(?!\d)")
SECRET_RE = re.compile(
    r"(?i)(?:sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|bearer\s+[A-Za-z0-9._-]+)"
)


def set_trace_id(trace_id: str) -> contextvars.Token[str]:
    """Bind a trace_id to the current execution context."""
    return _trace_id_var.set(trace_id)


def get_trace_id() -> str:
    """Return the active trace_id or '-' if unset."""
    return _trace_id_var.get()


def reset_trace_id(token: contextvars.Token[str]) -> None:
    """Reset the trace_id contextvar using its token."""
    _trace_id_var.reset(token)


def redact_sensitive_text(value: str) -> str:
    """Mask emails, phone numbers, and secret tokens in log strings."""
    redacted = SECRET_RE.sub("[REDACTED_SECRET]", value)
    redacted = EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


class TraceAndRedactionFilter(logging.Filter):
    """Attach trace_id and redact PII/secrets on log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = getattr(record, "trace_id", get_trace_id())
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True
