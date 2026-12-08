"""Centralized DRF exception handling."""

import logging
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from config.logging import get_trace_id

logger = logging.getLogger("autolead.api")


def centralized_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """Normalize all API errors into a consistent JSON envelope with trace_id."""
    trace_id = get_trace_id()
    response = drf_exception_handler(exc, context)

    if response is not None:
        code = getattr(exc, "default_code", "api_error")
        if isinstance(exc, APIException):
            code = getattr(exc, "default_code", code)
        payload = {
            "error": {
                "code": str(code),
                "message": _extract_message(response.data),
                "details": response.data,
                "trace_id": trace_id,
            }
        }
        response.data = payload
        return response

    if isinstance(exc, Http404):
        return Response(
            {
                "error": {
                    "code": "not_found",
                    "message": "The requested resource was not found.",
                    "details": None,
                    "trace_id": trace_id,
                }
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, PermissionDenied):
        return Response(
            {
                "error": {
                    "code": "permission_denied",
                    "message": "You do not have permission to perform this action.",
                    "details": None,
                    "trace_id": trace_id,
                }
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    if isinstance(exc, DjangoValidationError):
        return Response(
            {
                "error": {
                    "code": "validation_error",
                    "message": "Validation failed.",
                    "details": exc.message_dict if hasattr(exc, "message_dict") else exc.messages,
                    "trace_id": trace_id,
                }
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    logger.exception("Unhandled API exception", extra={"trace_id": trace_id})
    return Response(
        {
            "error": {
                "code": "internal_server_error",
                "message": "An unexpected internal error occurred.",
                "details": None,
                "trace_id": trace_id,
            }
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def _extract_message(data: Any) -> str:
    if isinstance(data, dict) and "detail" in data:
        return str(data["detail"])
    if isinstance(data, list) and data:
        return str(data[0])
    return "Request failed."
