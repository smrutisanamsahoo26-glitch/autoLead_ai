"""OpenTelemetry tracing setup with PII/secret attribute filtering."""

from collections.abc import Iterator
from contextlib import contextmanager
import time
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from config.logging import get_trace_id

FORBIDDEN_ATTR_KEYS = frozenset({"api_key", "password", "secret", "token", "prompt", "raw_message"})

_span_exporter = InMemorySpanExporter()
_provider = TracerProvider(resource=Resource.create({"service.name": "autolead-ai"}))
_provider.add_span_processor(SimpleSpanProcessor(_span_exporter))
trace.set_tracer_provider(_provider)


def get_tracer(name: str = "autolead.ai") -> trace.Tracer:
    return trace.get_tracer(name)


def get_exported_spans() -> list[Any]:
    """Return captured spans for diagnostics and automated tests."""
    return list(_span_exporter.get_finished_spans())


def clear_exported_spans() -> None:
    _span_exporter.clear()


def _sanitize_attributes(attrs: dict[str, Any] | None) -> dict[str, Any]:
    if not attrs:
        return {}
    safe: dict[str, Any] = {}
    for k, v in attrs.items():
        if any(bad in k.lower() for bad in FORBIDDEN_ATTR_KEYS):
            continue
        if v is not None:
            safe[k] = str(v) if not isinstance(v, (bool, int, float, str)) else v
    return safe


@contextmanager
def start_autolead_span(
    name: str,
    *,
    attributes: dict[str, Any] | None = None,
) -> Iterator[trace.Span]:
    """Start an OpenTelemetry span carrying correlation trace_id and sanitized attributes."""
    tracer = get_tracer()
    safe_attrs = _sanitize_attributes(attributes)
    safe_attrs.setdefault("autolead.trace_id", get_trace_id())
    start = time.monotonic()

    with tracer.start_as_current_span(name, attributes=safe_attrs) as span:
        ctx = span.get_span_context()
        span.set_attribute("span_id", format(ctx.span_id, "016x"))
        try:
            yield span
            span.set_attribute("execution_status", "success")
        except Exception as exc:
            span.set_attribute("execution_status", "error")
            span.set_attribute("error.type", type(exc).__name__)
            raise
        finally:
            duration_ms = int((time.monotonic() - start) * 1000)
            span.set_attribute("duration_ms", duration_ms)
