"""Deterministic ground-truth evaluation metrics and regression detection."""

from collections import defaultdict
from decimal import Decimal
import math
from typing import Any


def _percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    sorted_vals = sorted(values)
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


def _normalize_val(val: Any) -> Any:
    if isinstance(val, str):
        return val.strip().lower()
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return val


def compute_case_extraction_stats(
    expected: dict[str, Any], predicted: dict[str, Any]
) -> dict[str, Any]:
    """Compare expected vs predicted extracted fields deterministically."""
    exp_keys = {k: v for k, v in expected.items() if v is not None}
    pred_keys = {k: v for k, v in predicted.items() if v is not None}

    tp = 0
    fp = 0
    fn = 0

    for k, exp_v in exp_keys.items():
        if k in pred_keys and _normalize_val(pred_keys[k]) == _normalize_val(exp_v):
            tp += 1
        else:
            fn += 1

    for k in pred_keys:
        if k not in exp_keys:
            fp += 1
        elif _normalize_val(pred_keys[k]) != _normalize_val(exp_keys[k]):
            fp += 1

    exact_match = (tp == len(exp_keys)) and (fp == 0)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "expected_count": len(exp_keys),
        "exact_match": exact_match,
    }


def compute_run_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute classification, extraction, quality, reliability, and performance metrics."""
    n = len(records)
    if n == 0:
        return {}

    # 1. Classification
    labels = sorted(
        {r["expected_intent"] for r in records} | {r["predicted_intent"] for r in records}
    )
    confusion: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in labels} for exp in labels
    }
    tp_by_class: dict[str, int] = defaultdict(int)
    fp_by_class: dict[str, int] = defaultdict(int)
    fn_by_class: dict[str, int] = defaultdict(int)

    correct_cls = 0
    for r in records:
        exp = r["expected_intent"]
        pred = r["predicted_intent"]
        confusion[exp][pred] += 1
        if exp == pred:
            correct_cls += 1
            tp_by_class[exp] += 1
        else:
            fn_by_class[exp] += 1
            fp_by_class[pred] += 1

    precisions: list[float] = []
    recalls: list[float] = []
    f1s: list[float] = []
    for lbl in labels:
        tp = tp_by_class[lbl]
        fp = fp_by_class[lbl]
        fn = fn_by_class[lbl]
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * p * rec) / (p + rec) if (p + rec) > 0 else 0.0
        precisions.append(p)
        recalls.append(rec)
        f1s.append(f1)

    cls_metrics = {
        "accuracy": round(correct_cls / n, 4),
        "precision_macro": round(sum(precisions) / len(labels), 4),
        "recall_macro": round(sum(recalls) / len(labels), 4),
        "macro_f1": round(sum(f1s) / len(labels), 4),
        "confusion_matrix": confusion,
    }

    # 2. Extraction
    total_tp = sum(r["extraction"]["tp"] for r in records)
    total_fp = sum(r["extraction"]["fp"] for r in records)
    total_fn = sum(r["extraction"]["fn"] for r in records)
    total_exp = sum(r["extraction"]["expected_count"] for r in records)
    exact_matches = sum(1 for r in records if r["extraction"]["exact_match"])
    invalid_fields = sum(1 for r in records if not r.get("schema_valid", True))

    ext_metrics = {
        "field_level_accuracy": round(total_tp / total_exp, 4) if total_exp > 0 else 1.0,
        "populated_precision": round(total_tp / (total_tp + total_fp), 4)
        if (total_tp + total_fp) > 0
        else 1.0,
        "populated_recall": round(total_tp / (total_tp + total_fn), 4)
        if (total_tp + total_fn) > 0
        else 1.0,
        "exact_match_accuracy": round(exact_matches / n, 4),
        "invalid_field_rate": round(invalid_fields / n, 4),
    }

    # 3. Response quality
    grounded = sum(1 for r in records if r.get("grounding_passed", True))
    relevance_avg = sum(float(r.get("relevance_score", 1.0)) for r in records) / n
    compliant = sum(1 for r in records if r.get("policy_compliant", True))
    human_ratings = [float(r["human_rating"]) for r in records if r.get("human_rating") is not None]

    quality_metrics = {
        "groundedness_rate": round(grounded / n, 4),
        "relevance_rate": round(relevance_avg, 4),
        "policy_compliance_rate": round(compliant / n, 4),
        "human_evaluation_avg": round(sum(human_ratings) / len(human_ratings), 2)
        if human_ratings
        else None,
    }

    # 4. Reliability
    success_count = sum(1 for r in records if r.get("success", True))
    retried = sum(1 for r in records if r.get("retry_count", 0) > 0)
    schema_fails = sum(1 for r in records if not r.get("schema_valid", True))

    reliability_metrics = {
        "success_rate": round(success_count / n, 4),
        "failure_rate": round((n - success_count) / n, 4),
        "retry_rate": round(retried / n, 4),
        "schema_validation_failure_rate": round(schema_fails / n, 4),
    }

    # 5. Performance
    latencies = [int(r.get("latency_ms", 0)) for r in records]
    in_tokens = sum(int(r.get("input_tokens", 0)) for r in records)
    out_tokens = sum(int(r.get("output_tokens", 0)) for r in records)
    total_cost = sum(Decimal(str(r.get("estimated_cost_usd", "0"))) for r in records)

    perf_metrics = {
        "p50_latency_ms": _percentile(latencies, 50),
        "p95_latency_ms": _percentile(latencies, 95),
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        "cost_per_task_usd": str((total_cost / Decimal(n)).quantize(Decimal("0.000001"))),
        "cost_per_successful_conversation_usd": str(
            (total_cost / Decimal(max(1, success_count))).quantize(Decimal("0.000001"))
        ),
    }

    return {
        "classification": cls_metrics,
        "extraction": ext_metrics,
        "response_quality": quality_metrics,
        "reliability": reliability_metrics,
        "performance": perf_metrics,
    }


CRITICAL_METRIC_PATHS = [
    ("classification", "accuracy"),
    ("classification", "macro_f1"),
    ("extraction", "field_level_accuracy"),
    ("response_quality", "policy_compliance_rate"),
    ("reliability", "success_rate"),
]


def detect_regression(
    *,
    current_metrics: dict[str, Any],
    baseline_metrics: dict[str, Any],
    tolerance: float = 0.02,
) -> tuple[bool, dict[str, Any]]:
    """Flag regression if any critical metric drops below baseline minus tolerance."""
    regressions: list[dict[str, Any]] = []
    for section, key in CRITICAL_METRIC_PATHS:
        cur_val = current_metrics.get(section, {}).get(key)
        base_val = baseline_metrics.get(section, {}).get(key)
        if cur_val is None or base_val is None:
            continue
        delta = round(float(cur_val) - float(base_val), 4)
        if delta < -tolerance:
            regressions.append(
                {
                    "metric": f"{section}.{key}",
                    "baseline": float(base_val),
                    "current": float(cur_val),
                    "delta": delta,
                }
            )
    return len(regressions) > 0, {"regressions": regressions, "tolerance": tolerance}
