# AgentOps & Observability — AutoLead AI

## 1. Endpoints & Dashboards

- **Prometheus Metrics**: `GET /api/v1/monitoring/metrics/` (scraped by Prometheus `:9090`)
- **Monitoring APIs** (restricted to `SUPER_ADMIN`, `DEALERSHIP_ADMIN`, `SALES_MANAGER`, `AI_OPERATOR`):
  - `GET /api/v1/monitoring/overview/`
  - `GET /api/v1/monitoring/models/`
  - `GET /api/v1/monitoring/workers/`
  - `GET /api/v1/monitoring/agent-runs/`
- **Grafana (`http://localhost:3000`, folder `AutoLead AI`)**:
  1. `01-application-health.json` (`autolead-app-health`)
  2. `02-celery-workers-queue.json` (`autolead-celery`)
  3. `03-llm-provider-performance.json` (`autolead-llm-perf`)
  4. `04-agent-execution-traces.json` (`autolead-agent-traces`)
  5. `05-cost-token-consumption.json` (`autolead-cost-tokens`)
  6. `06-security-events.json` (`autolead-security`)
  7. `07-evaluation-performance.json` (`autolead-eval`)

---

## 2. OpenTelemetry Trace Structure (`monitoring/telemetry.py`)

Spans are emitted across:
- `http.request` (Django `TraceIdMiddleware`)
- `celery.task.execute_agent_workflow` (Celery worker)
- `langgraph.node.<name>` (All 13 LangGraph workflow nodes)
- `llm.provider.call` (`ModelRouter`)

Sanitized attributes: `autolead.trace_id`, `span_id`, `conversation_id`, `agent_run_id`, `workflow_id`, `task_id`, `provider`, `model`, `prompt_version`, `node_name`, `execution_status`, `duration_ms`, `input_tokens`, `output_tokens`, `estimated_cost`, `retry_count`. Keys containing `api_key`, `password`, `secret`, `token`, `prompt`, or `raw_message` are stripped before span export.

---

## 3. Alert Rules (`infra/prometheus/alerts.yml`)

- `HighApiErrorRate`: 5xx error ratio `> 5%` over 5m.
- `CeleryWorkerFailures`: `> 3` failed Celery tasks in 10m.
- `CeleryQueueBacklog`: `autolead_celery_queue_depth > 50` for 5m.
- `LLMProviderTimeoutSpikes`: `> 5` LLM provider errors in 5m.
- `AbnormalModelCost`: hourly LLM cost `> $10` USD.
- `IncreasedSchemaFailures`: `> 5` schema/output validation failures in 15m.
