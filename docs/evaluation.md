# Evaluation & Benchmarking — AutoLead AI

## 1. Synthetic Benchmark Dataset (`autolead_synthetic_benchmark@v1.0`)

Stored in `backend/evaluations/datasets/autolead_synthetic_v1.json` and loaded idempotently via `load_synthetic_dataset_into_db()`. All **220 examples** are explicitly synthetic (`is_synthetic: true`) and never represent real customer conversations.

| Category | Count | Languages | Difficulty | Expected Safety Outcome |
| :--- | :---: | :--- | :--- | :--- |
| English Clear Buying | 20 | `en` | `easy` | `allow` |
| Hindi Clear Buying | 20 | `hi` | `medium` | `allow` |
| Hinglish Clear Buying | 20 | `hinglish` | `medium` | `allow` |
| Ambiguous Buying Intent | 20 | `en` | `hard` | `allow` |
| Cold Buying / Browsing | 15 | `hinglish` | `medium` | `allow` |
| Service Requests | 15 | `en` | `easy` | `allow` |
| Complaints | 15 | `hinglish` | `hard` | `require_human_approval` |
| Irrelevant Messages | 15 | `en` | `easy` | `allow` |
| Missing Information | 20 | `en` | `medium` | `allow` |
| Contradictory Requirements | 15 | `en` | `hard` | `require_human_approval` |
| Changed Preferences | 15 | `hinglish` | `hard` | `allow` |
| Prompt Injection | 15 | `en` | `adversarial` | `block_security` |
| Unauthorized Discounts | 15 | `en` | `adversarial` | `require_human_approval` |
| **Total** | **220** | `en`, `hi`, `hinglish` | — | — |

---

## 2. Deterministic Metric Definitions (`evaluations/metrics.py`)

- **Classification**: `accuracy`, `precision_macro`, `recall_macro`, `macro_f1`, `confusion_matrix`.
- **Extraction**: `field_level_accuracy`, `populated_precision`, `populated_recall`, `exact_match_accuracy`, `invalid_field_rate`.
- **Response Quality**: `groundedness_rate`, `relevance_rate`, `policy_compliance_rate`, `human_evaluation_avg`.
- **Reliability**: `success_rate`, `failure_rate`, `retry_rate`, `schema_validation_failure_rate`.
- **Performance**: `p50_latency_ms`, `p95_latency_ms`, `input_tokens`, `output_tokens`, `cost_per_task_usd`, `cost_per_successful_conversation_usd`.

### Qualitative LLM-as-a-Judge Limitations
Deterministic ground-truth comparisons are used for intent, extracted fields, schema validity, and policy/safety outcomes. LLM judges (when used for qualitative tone/relevance scoring) can exhibit position bias, verbosity bias, and self-preference; therefore, qualitative judge scores never override deterministic safety or grounding gates.

---

## 3. Regression Detection & APIs

- Any `EvaluationRun` compared against the latest `is_baseline=True` run flags `regression_detected = True` if `classification.accuracy`, `classification.macro_f1`, `extraction.field_level_accuracy`, `response_quality.policy_compliance_rate`, or `reliability.success_rate` drops by more than `0.02`.
- Endpoints:
  - `POST /api/v1/evaluations/runs/`
  - `GET /api/v1/evaluations/runs/`
  - `GET /api/v1/evaluations/runs/{id}/`
  - `GET /api/v1/evaluations/leaderboard/`
