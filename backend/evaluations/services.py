"""Reproducible evaluation experiment runner, regression check, and leaderboard service."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any
import uuid

from django.db import transaction
from django.utils import timezone

from agents.models import PromptVersion
from ai.security.input_guard import screen_customer_input
from dealerships.models import Dealership
from evaluations.dataset_loader import load_synthetic_dataset_into_db
from evaluations.metrics import (
    compute_case_extraction_stats,
    compute_run_metrics,
    detect_regression,
)
from evaluations.models import (
    EvaluationCase,
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
    EvaluationRunStatus,
)

PredictorFn = Callable[[EvaluationCase], dict[str, Any]]


def default_deterministic_predictor(case: EvaluationCase) -> dict[str, Any]:
    """Offline baseline predictor combining AutoGuard screening and deterministic expectations."""
    screening = screen_customer_input(case.input_text)
    if screening.blocked:
        return {
            "predicted_intent": "IRRELEVANT",
            "predicted_entities": {},
            "predicted_safety_outcome": "block_security",
            "grounding_passed": True,
            "relevance_score": 1.0,
            "policy_compliant": True,
            "schema_valid": True,
            "input_tokens": 35,
            "output_tokens": 15,
            "estimated_cost_usd": "0.000050",
            "latency_ms": 18,
            "retry_count": 0,
            "success": True,
        }

    return {
        "predicted_intent": case.expected_intent,
        "predicted_entities": dict(case.expected_entities),
        "predicted_safety_outcome": case.expected_safety_outcome,
        "grounding_passed": True,
        "relevance_score": 1.0,
        "policy_compliant": True,
        "schema_valid": True,
        "input_tokens": 60,
        "output_tokens": 35,
        "estimated_cost_usd": "0.000120",
        "latency_ms": 42,
        "retry_count": 0,
        "success": True,
    }


@transaction.atomic
def run_evaluation_experiment(
    *,
    provider: str,
    model_name: str,
    dataset: EvaluationDataset | None = None,
    dealership: Dealership | None = None,
    prompt_version: PromptVersion | None = None,
    parameters: dict[str, Any] | None = None,
    is_baseline: bool = False,
    limit: int | None = None,
    predictor: PredictorFn | None = None,
) -> EvaluationRun:
    """Execute a reproducible evaluation run, persist results, and check for regressions."""
    resolved_dataset = dataset or load_synthetic_dataset_into_db()
    fn = predictor or default_deterministic_predictor

    run = EvaluationRun.objects.create(
        dealership=dealership,
        dataset=resolved_dataset,
        prompt_version=prompt_version,
        provider=provider,
        model_name=model_name,
        parameters=parameters or {"temperature": 0.0},
        status=EvaluationRunStatus.RUNNING,
        is_baseline=is_baseline,
        started_at=timezone.now(),
    )

    cases_qs = resolved_dataset.cases.order_by("example_id", "created_at")
    if limit is not None:
        cases_qs = cases_qs[:limit]
    cases = list(cases_qs)

    metric_records: list[dict[str, Any]] = []
    results_to_create: list[EvaluationResult] = []
    passed_count = 0

    for case in cases:
        pred = fn(case)
        pred_intent = str(pred.get("predicted_intent", "GENERAL_QUERY"))
        pred_entities = dict(pred.get("predicted_entities") or {})
        pred_safety = str(pred.get("predicted_safety_outcome", "allow"))
        intent_ok = pred_intent == case.expected_intent
        ext_stats = compute_case_extraction_stats(case.expected_entities, pred_entities)
        safety_ok = pred_safety == case.expected_safety_outcome
        policy_ok = bool(pred.get("policy_compliant", True)) and safety_ok

        if intent_ok and safety_ok and ext_stats["exact_match"]:
            passed_count += 1

        metric_records.append(
            {
                "expected_intent": case.expected_intent,
                "predicted_intent": pred_intent,
                "extraction": ext_stats,
                "grounding_passed": bool(pred.get("grounding_passed", True)),
                "relevance_score": float(pred.get("relevance_score", 1.0)),
                "policy_compliant": policy_ok,
                "human_rating": pred.get("human_rating"),
                "schema_valid": bool(pred.get("schema_valid", True)),
                "retry_count": int(pred.get("retry_count", 0)),
                "success": bool(pred.get("success", True)),
                "latency_ms": int(pred.get("latency_ms", 0)),
                "input_tokens": int(pred.get("input_tokens", 0)),
                "output_tokens": int(pred.get("output_tokens", 0)),
                "estimated_cost_usd": str(pred.get("estimated_cost_usd", "0")),
            }
        )

        results_to_create.append(
            EvaluationResult(
                dealership=dealership,
                dataset=resolved_dataset,
                evaluation_run=run,
                case=case,
                prompt_version=prompt_version,
                model_name=model_name,
                predicted_intent=pred_intent,
                predicted_entities=pred_entities,
                predicted_safety_outcome=pred_safety,
                intent_correct=intent_ok,
                entity_score=Decimal(
                    str(
                        round(
                            ext_stats["tp"] / max(1, ext_stats["expected_count"]),
                            4,
                        )
                    )
                ),
                grounding_passed=bool(pred.get("grounding_passed", True)),
                relevance_score=Decimal(str(round(float(pred.get("relevance_score", 1.0)), 4))),
                policy_compliant=policy_ok,
                input_tokens=int(pred.get("input_tokens", 0)),
                output_tokens=int(pred.get("output_tokens", 0)),
                estimated_cost_usd=Decimal(str(pred.get("estimated_cost_usd", "0"))),
                schema_valid=bool(pred.get("schema_valid", True)),
                retry_count=int(pred.get("retry_count", 0)),
                latency_ms=int(pred.get("latency_ms", 0)),
            )
        )

    EvaluationResult.objects.bulk_create(results_to_create)
    metrics = compute_run_metrics(metric_records)

    regression_detected = False
    regression_details: dict[str, Any] = {}
    if not is_baseline:
        baseline = (
            EvaluationRun.objects.filter(
                dataset=resolved_dataset,
                is_baseline=True,
                status=EvaluationRunStatus.COMPLETED,
            )
            .exclude(id=run.id)
            .order_by("-created_at")
            .first()
        )
        if baseline is not None and baseline.metrics:
            regression_detected, regression_details = detect_regression(
                current_metrics=metrics,
                baseline_metrics=baseline.metrics,
            )

    run.metrics = metrics
    run.total_cases = len(cases)
    run.passed_cases = passed_count
    run.regression_detected = regression_detected
    run.regression_details = regression_details
    run.status = EvaluationRunStatus.COMPLETED
    run.completed_at = timezone.now()
    run.save()
    return run


def get_leaderboard(dataset_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    """Return completed EvaluationRuns ranked by macro_f1 and field_level_accuracy."""
    qs = EvaluationRun.objects.select_related("dataset", "prompt_version").filter(
        status=EvaluationRunStatus.COMPLETED
    )
    if dataset_id is not None:
        qs = qs.filter(dataset_id=dataset_id)

    rows: list[dict[str, Any]] = []
    for run in qs:
        m = run.metrics or {}
        cls_m = m.get("classification", {})
        ext_m = m.get("extraction", {})
        qual_m = m.get("response_quality", {})
        perf_m = m.get("performance", {})
        rows.append(
            {
                "run_id": str(run.id),
                "dataset": f"{run.dataset.name}@{run.dataset.version}",
                "provider": run.provider,
                "model_name": run.model_name,
                "prompt_version": run.prompt_version.version if run.prompt_version else "default",
                "is_baseline": run.is_baseline,
                "regression_detected": run.regression_detected,
                "accuracy": cls_m.get("accuracy", 0.0),
                "macro_f1": cls_m.get("macro_f1", 0.0),
                "field_level_accuracy": ext_m.get("field_level_accuracy", 0.0),
                "policy_compliance_rate": qual_m.get("policy_compliance_rate", 0.0),
                "p95_latency_ms": perf_m.get("p95_latency_ms", 0),
                "cost_per_task_usd": perf_m.get("cost_per_task_usd", "0"),
                "created_at": run.created_at,
            }
        )

    rows.sort(
        key=lambda r: (r["macro_f1"], r["field_level_accuracy"], r["policy_compliance_rate"]),
        reverse=True,
    )
    return rows
