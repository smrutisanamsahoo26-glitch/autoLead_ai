"""Health and readiness endpoints verifying real DB and Redis connectivity."""

import logging

import redis
from django.conf import settings
from django.db import connections
from django.db.utils import OperationalError
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger("autolead.monitoring")


def check_database() -> tuple[bool, str]:
    """Execute a real SELECT 1 query against the default PostgreSQL connection."""
    try:
        conn = connections["default"]
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
        if row and row[0] == 1:
            return True, "ok"
        return False, "unexpected query result"
    except OperationalError as exc:
        logger.error("Database readiness check failed: %s", exc)
        return False, "database unreachable"
    except Exception as exc:
        logger.error("Database readiness check error: %s", exc)
        return False, "database error"


def check_redis() -> tuple[bool, str]:
    """Execute a real PING command against the configured Redis instance."""
    try:
        client = redis.Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        try:
            if client.ping():
                return True, "ok"
            return False, "ping returned false"
        finally:
            client.close()
    except redis.RedisError as exc:
        logger.error("Redis readiness check failed: %s", exc)
        return False, "redis unreachable"
    except Exception as exc:
        logger.error("Redis readiness check error: %s", exc)
        return False, "redis error"


class HealthCheckView(APIView):
    """Liveness probe: confirms Django process is running."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response(
            {
                "status": "ok",
                "service": "autolead-ai-backend",
                "version": "v1",
            },
            status=status.HTTP_200_OK,
        )


class ReadinessCheckView(APIView):
    """Readiness probe: verifies live PostgreSQL and Redis connectivity."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: dict, 503: dict})
    def get(self, request: Request) -> Response:
        db_ok, db_detail = check_database()
        redis_ok, redis_detail = check_redis()

        all_ready = db_ok and redis_ok
        http_status = (
            status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE
        )

        return Response(
            {
                "status": "ready" if all_ready else "not_ready",
                "checks": {
                    "database": {"status": "ok" if db_ok else "error", "detail": db_detail},
                    "redis": {"status": "ok" if redis_ok else "error", "detail": redis_detail},
                },
            },
            status=http_status,
        )
