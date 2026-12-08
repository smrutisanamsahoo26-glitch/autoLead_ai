"""Tests for /api/v1/health/ and /api/v1/health/ready/ endpoints."""

from unittest.mock import patch

import pytest
import redis
from django.db.utils import OperationalError
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_health_liveness_returns_200() -> None:
    client = APIClient()
    response = client.get("/api/v1/health/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "X-Trace-Id" in response.headers


@pytest.mark.django_db
def test_readiness_returns_200_with_live_dependencies() -> None:
    client = APIClient()
    response = client.get("/api/v1/health/ready/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"


@pytest.mark.django_db
def test_readiness_returns_503_when_database_fails() -> None:
    client = APIClient()
    with patch("monitoring.views.connections") as mock_connections:
        mock_connections.__getitem__.return_value.cursor.side_effect = OperationalError(
            "connection refused"
        )
        response = client.get("/api/v1/health/ready/")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["redis"]["status"] == "ok"


@pytest.mark.django_db
def test_readiness_returns_503_when_redis_fails() -> None:
    client = APIClient()
    with patch("monitoring.views.redis.Redis.from_url") as mock_redis_from_url:
        mock_redis_from_url.return_value.ping.side_effect = redis.ConnectionError(
            "redis unreachable"
        )
        response = client.get("/api/v1/health/ready/")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "error"
