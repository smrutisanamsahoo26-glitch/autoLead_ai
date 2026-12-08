"""Request middleware for trace correlation, OpenTelemetry, and Prometheus HTTP metrics."""

from collections.abc import Callable
import time
import uuid

from django.http import HttpRequest, HttpResponse

from config.logging import reset_trace_id, set_trace_id
from monitoring.metrics import (
    HTTP_ERRORS_TOTAL,
    HTTP_REQUEST_LATENCY_SECONDS,
    HTTP_REQUESTS_TOTAL,
)
from monitoring.telemetry import start_autolead_span


def _path_group(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 3 and parts[0] == "api":
        return f"/{parts[0]}/{parts[1]}/{parts[2]}/"
    return path[:64]


class TraceIdMiddleware:
    """Attach X-Trace-Id, create OTel HTTP span, and record Prometheus HTTP metrics."""

    HEADER_NAME = "HTTP_X_TRACE_ID"
    RESPONSE_HEADER = "X-Trace-Id"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        trace_id = request.META.get(self.HEADER_NAME) or str(uuid.uuid4())
        request.trace_id = trace_id  # type: ignore[attr-defined]
        token = set_trace_id(trace_id)
        start = time.monotonic()
        group = _path_group(request.path)

        try:
            with start_autolead_span(
                "http.request",
                attributes={"http.method": request.method, "http.path_group": group},
            ) as span:
                response = self.get_response(request)
                status_code = str(response.status_code)
                span.set_attribute("http.status_code", response.status_code)
                response[self.RESPONSE_HEADER] = trace_id
                HTTP_REQUESTS_TOTAL.labels(
                    method=request.method, path_group=group, status_code=status_code
                ).inc()
                if response.status_code >= 400:
                    HTTP_ERRORS_TOTAL.labels(status_code=status_code).inc()
                return response
        finally:
            HTTP_REQUEST_LATENCY_SECONDS.labels(
                method=request.method, path_group=group
            ).observe(time.monotonic() - start)
            reset_trace_id(token)
