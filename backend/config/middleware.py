"""Request middleware for trace correlation."""

import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from config.logging import reset_trace_id, set_trace_id


class TraceIdMiddleware:
    """Attach a unique or propagated X-Trace-Id to every request and response."""

    HEADER_NAME = "HTTP_X_TRACE_ID"
    RESPONSE_HEADER = "X-Trace-Id"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        trace_id = request.META.get(self.HEADER_NAME) or str(uuid.uuid4())
        request.trace_id = trace_id  # type: ignore[attr-defined]
        token = set_trace_id(trace_id)
        try:
            response = self.get_response(request)
            response[self.RESPONSE_HEADER] = trace_id
            return response
        finally:
            reset_trace_id(token)
