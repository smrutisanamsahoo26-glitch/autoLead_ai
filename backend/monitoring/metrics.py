"""Prometheus metrics for Application, Workers, and AI observability."""

from prometheus_client import Counter, Gauge, Histogram

# Application metrics
HTTP_REQUESTS_TOTAL = Counter(
    "autolead_http_requests_total",
    "Total HTTP requests processed by Django.",
    ["method", "path_group", "status_code"],
)
HTTP_REQUEST_LATENCY_SECONDS = Histogram(
    "autolead_http_request_latency_seconds",
    "HTTP request latency in seconds.",
    ["method", "path_group"],
)
HTTP_ERRORS_TOTAL = Counter(
    "autolead_http_errors_total",
    "Total HTTP 5xx/4xx errors.",
    ["status_code"],
)

# Celery worker metrics
CELERY_QUEUE_DEPTH = Gauge(
    "autolead_celery_queue_depth",
    "Current queued/retrying workflow count.",
)
CELERY_TASKS_TOTAL = Counter(
    "autolead_celery_tasks_total",
    "Total Celery tasks executed.",
    ["task_name", "status"],
)
CELERY_TASK_RETRIES_TOTAL = Counter(
    "autolead_celery_task_retries_total",
    "Total Celery task retries.",
    ["task_name"],
)
CELERY_TASK_LATENCY_SECONDS = Histogram(
    "autolead_celery_task_latency_seconds",
    "Celery task execution latency in seconds.",
    ["task_name"],
)
CELERY_WORKERS_UP = Gauge(
    "autolead_celery_workers_up",
    "Number of active Celery workers observed.",
)

# AI & AgentOps metrics
LLM_CALLS_TOTAL = Counter(
    "autolead_llm_calls_total",
    "Total LLM provider calls.",
    ["provider", "model", "task_category", "status"],
)
LLM_LATENCY_SECONDS = Histogram(
    "autolead_llm_latency_seconds",
    "LLM provider call latency in seconds.",
    ["provider", "model"],
)
LLM_TOKENS_TOTAL = Counter(
    "autolead_llm_tokens_total",
    "Total LLM tokens consumed.",
    ["provider", "model", "direction"],
)
LLM_COST_USD_TOTAL = Counter(
    "autolead_llm_cost_usd_total",
    "Estimated LLM cost in USD.",
    ["provider", "model"],
)
LLM_FALLBACKS_TOTAL = Counter(
    "autolead_llm_fallbacks_total",
    "Total model router fallbacks triggered.",
    ["task_category", "selected_provider"],
)
SCHEMA_VALIDATION_FAILURES_TOTAL = Counter(
    "autolead_schema_validation_failures_total",
    "Total AI schema or output validation failures.",
    ["stage"],
)
HUMAN_HANDOVERS_TOTAL = Counter(
    "autolead_human_handovers_total",
    "Total conversations escalated to HumanLoop.",
    ["reason"],
)
GUARDRAIL_BLOCKS_TOTAL = Counter(
    "autolead_guardrail_blocks_total",
    "Total AutoGuard security blocks.",
    ["event_type"],
)
