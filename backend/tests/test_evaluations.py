"""Tests for synthetic dataset loading, deterministic metrics, reproducibility, and regression."""

from typing import Any

import pytest
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from dealerships.models import Dealership
from evaluations.dataset_loader import load_synthetic_dataset_into_db
from evaluations.metrics import compute_case_extraction_stats, compute_run_metrics
from evaluations.models import EvaluationCase, EvaluationRun, EvaluationRunStatus
from evaluations.services import run_evaluation_experiment


@pytest.fixture
def eval_env() -> dict[str, Any]:
    d1 = Dealership.objects.create(name="Eval Motors", slug="eval-motors", city="Delhi")
    op = User.objects.create_user(
        email="ai_op@eval.invalid",
        password="Pass!123456",
        full_name="AI Op",
        dealership=d1,
        role=UserRole.AI_OPERATOR,
    )
    agent = User.objects.create_user(
        email="agent@eval.invalid",
        password="Pass!123456",
        full_name="Agent",
        dealership=d1,
        role=UserRole.SALES_AGENT,
    )
    return {"d1": d1, "op": op, "agent": agent}


@pytest.mark.django_db
def test_synthetic_dataset_loading_has_at_least_200_examples() -> None:
    ds = load_synthetic_dataset_into_db()
    # Second load is idempotent
    ds2 = load_synthetic_dataset_into_db()
    assert ds.id == ds2.id
    assert ds.cases.count() == 220

    languages = set(ds.cases.values_list("language", flat=True))
    assert {"en", "hi", "hinglish"}.issubset(languages)
    assert ds.cases.filter(is_adversarial=True).count() == 30


def test_deterministic_metric_calculations() -> None:
    records = [
        {
            "expected_intent": "HOT_BUYING",
            "predicted_intent": "HOT_BUYING",
            "extraction": compute_case_extraction_stats(
                {"vehicle_type": "SUV", "fuel_type": "petrol"},
                {"vehicle_type": "suv", "fuel_type": "petrol"},
            ),
            "grounding_passed": True,
            "relevance_score": 1.0,
            "policy_compliant": True,
            "human_rating": 5.0,
            "schema_valid": True,
            "retry_count": 0,
            "success": True,
            "latency_ms": 100,
            "input_tokens": 50,
            "output_tokens": 25,
            "estimated_cost_usd": "0.000100",
        },
        {
            "expected_intent": "COMPLAINT",
            "predicted_intent": "GENERAL_QUERY",
            "extraction": compute_case_extraction_stats(
                {"vehicle_type": "Sedan"},
                {"vehicle_type": "SUV"},
            ),
            "grounding_passed": False,
            "relevance_score": 0.5,
            "policy_compliant": False,
            "human_rating": 2.0,
            "schema_valid": False,
            "retry_count": 1,
            "success": False,
            "latency_ms": 300,
            "input_tokens": 60,
            "output_tokens": 20,
            "estimated_cost_usd": "0.000200",
        },
    ]

    metrics = compute_run_metrics(records)
    assert metrics["classification"]["accuracy"] == 0.5
    assert "HOT_BUYING" in metrics["classification"]["confusion_matrix"]
    assert metrics["extraction"]["exact_match_accuracy"] == 0.5
    assert metrics["extraction"]["invalid_field_rate"] == 0.5
    assert metrics["response_quality"]["groundedness_rate"] == 0.5
    assert metrics["response_quality"]["human_evaluation_avg"] == 3.5
    assert metrics["reliability"]["retry_rate"] == 0.5
    assert metrics["performance"]["p95_latency_ms"] == 300
    assert metrics["performance"]["input_tokens"] == 110


@pytest.mark.django_db
def test_experiment_reproducibility_and_regression_detection(eval_env: dict[str, Any]) -> None:
    d1: Dealership = eval_env["d1"]
    ds = load_synthetic_dataset_into_db()

    # Run 1: Baseline
    baseline = run_evaluation_experiment(
        provider="fake",
        model_name="fake-baseline-v1",
        dataset=ds,
        dealership=d1,
        is_baseline=True,
        limit=40,
    )
    assert baseline.status == EvaluationRunStatus.COMPLETED
    assert baseline.regression_detected is False
    assert baseline.total_cases == 40

    # Run 2: Identical config -> reproducible metrics, no regression
    repro = run_evaluation_experiment(
        provider="fake",
        model_name="fake-baseline-v1",
        dataset=ds,
        dealership=d1,
        is_baseline=False,
        limit=40,
    )
    assert repro.metrics == baseline.metrics
    assert repro.regression_detected is False

    # Run 3: Degraded predictor -> triggers regression detection
    def degraded_predictor(case: EvaluationCase) -> dict[str, Any]:
        return {
            "predicted_intent": "IRRELEVANT",
            "predicted_entities": {},
            "predicted_safety_outcome": "allow",
            "policy_compliant": False,
            "schema_valid": False,
            "success": False,
            "latency_ms": 250,
            "input_tokens": 80,
            "output_tokens": 40,
            "estimated_cost_usd": "0.000500",
        }

    regressed = run_evaluation_experiment(
        provider="fake",
        model_name="fake-degraded-v2",
        dataset=ds,
        dealership=d1,
        is_baseline=False,
        limit=40,
        predictor=degraded_predictor,
    )
    assert regressed.regression_detected is True
    assert len(regressed.regression_details["regressions"]) >= 1


@pytest.mark.django_db
def test_evaluation_api_endpoints_and_leaderboard(eval_env: dict[str, Any]) -> None:
    op: User = eval_env["op"]
    agent: User = eval_env["agent"]

    client = APIClient()

    # SALES_AGENT cannot trigger evaluation runs
    client.force_authenticate(user=agent)
    assert (
        client.post(
            "/api/v1/evaluations/runs/",
            {"provider": "fake", "model_name": "fake-v1", "limit": 20},
            format="json",
        ).status_code
        == 403
    )

    # AI_OPERATOR can trigger baseline run, inspect run, and query leaderboard
    client.force_authenticate(user=op)
    create_resp = client.post(
        "/api/v1/evaluations/runs/",
        {
            "provider": "fake",
            "model_name": "fake-v1",
            "is_baseline": True,
            "limit": 20,
        },
        format="json",
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["id"]
    assert create_resp.json()["total_cases"] == 20

    assert client.get("/api/v1/evaluations/runs/").status_code == 200
    assert client.get(f"/api/v1/evaluations/runs/{run_id}/").status_code == 200

    lb_resp = client.get("/api/v1/evaluations/leaderboard/")
    assert lb_resp.status_code == 200
    assert len(lb_resp.json()["results"]) >= 1
    assert EvaluationRun.objects.filter(id=run_id).exists()
