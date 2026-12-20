# AutoLead AI

Multi-tenant AI-powered automotive dealership lead qualification, conversational sales assistant, and business intelligence platform built with **Django 5**, **LangGraph**, **Celery**, **PostgreSQL**, **Redis**, **OpenTelemetry**, **Prometheus**, **Grafana**, and **React + TypeScript**.

---

## 1. Problem Statement

Automotive dealerships receive high volumes of inbound inquiries across web, WhatsApp, and SMS in English, Hindi, and Hinglish. Sales teams struggle with slow response times, inconsistent lead qualification, manual inventory lookups, unmonitored discount promises, and fragmented CRM/BI reporting.

**AutoLead AI** automates inbound lead triage, entity extraction, inventory-grounded response generation, and natural-language analytics while enforcing strict multi-tenant isolation, deterministic guardrails (**AutoGuard**), and human-in-the-loop approval (**HumanLoop**) before sensitive customer actions are sent.

---

## 2. Main Capabilities

- **Multilingual Conversational AI (English, Hindi, Hinglish)**: 13-node stateful **LangGraph** workflow (`classify_intent` -> `extract_entities` -> `retrieve_inventory` -> `generate_response` -> `validate_output` -> `apply_business_rules` -> `request_human_approval` / `deliver_response`) with PostgreSQL-backed durable checkpointing (`AgentWorkflowCheckpoint`).
- **Multi-Provider Model Router**: Task-based routing across `GeminiLLMProvider`, `OpenAILLMProvider`, and `FakeLLMProvider` (offline CI) with bounded retries, exponential backoff, circuit breakers, and per-call token/cost tracking.
- **Asynchronous Workflow Engine**: Transactional **Outbox** pattern (`OutboxEvent`) + **Celery** + **Redis** + **Celery Beat** with persistent `WorkflowExecution` state tracking.
- **HumanLoop & Messaging Abstraction**: Pending approval queue (`approve`, `reject`, `edit`, `assign`), conversation takeover, audit trails, and `BaseChannel` (`SimulatedChannel`, plus `WhatsAppChannel` and `SMSChannel` interfaces).
- **AutoGuard AI Security**: Deterministic prompt-injection screening, indirect-injection sanitization, PII redaction, strict `ToolRegistry` allowlisting, output price/grounding validation, and `SecurityEvent` / `AIGovernanceRecord` logging.
- **DealerCopilot BI Assistant**: Role-gated natural-language analytics using 6 predefined business tools plus constrained read-only SQL generation (`SELECT`-only, allowlisted tables, `LIMIT` enforcement).
- **Evaluation & AgentOps**: 220-case synthetic benchmark (`autolead_synthetic_benchmark@v1.0`), regression detection, OpenTelemetry tracing, Prometheus metrics, and 7 pre-provisioned Grafana dashboards.
- **React SaaS Dashboard**: 14-page responsive UI with Tailwind CSS, Recharts, JWT auth, and live API integration.

---

## 3. Architecture Diagram

```mermaid
flowchart LR
    Customer["Customer / Webhook"] --> Nginx["Nginx / React Frontend"]
    Nginx --> API["Django REST API (Gunicorn)"]
    API --> PG[("PostgreSQL 16")]
    API --> Outbox["Transactional Outbox"]
    Outbox --> Redis[("Redis 7")]
    Redis --> Worker["Celery Worker"]
    Worker --> LG["LangGraph 13-Node Agent"]
    LG --> Guard["AutoGuard Security"]
    LG --> Router["Model Router (Gemini / OpenAI / Fake)"]
    LG --> PG
    LG --> Human["HumanLoop Review Queue"]
    API --> OTel["OpenTelemetry Collector"]
    Worker --> OTel
    API --> Prom["Prometheus"]
    OTel --> Prom
    Prom --> Graf["Grafana (7 Dashboards)"]
```

See [architecture.md](docs/architecture.md) and [ADRs](docs/adr/) for detailed design decisions.

---

## 4. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend & API** | Python 3.12, Django 5.1, Django REST Framework, SimpleJWT, drf-spectacular (OpenAPI 3), WhiteNoise, Gunicorn |
| **AI & Orchestration** | LangGraph, Pydantic v2, `httpx`, Gemini API, OpenAI API |
| **Async & Scheduling** | Celery 5.4, django-celery-beat, Redis 7, Transactional Outbox |
| **Database** | PostgreSQL 16 (UUID primary keys, `dj-database-url`) |
| **Frontend** | React 18, TypeScript, Vite 5, Tailwind CSS, React Router, Recharts, Vitest |
| **Observability** | OpenTelemetry SDK + Collector, `prometheus-client`, Prometheus, Grafana, `python-json-logger` |
| **Infrastructure** | Docker, Docker Compose, Nginx 1.27 |

---

## 5. Database Design

AutoLead AI uses **PostgreSQL 16** as its single source of truth (never SQLite) with `dealership_id` tenant scoping across all business tables:
- **Core CRM & Inventory**: `dealerships`, `users`, `customers`, `vehicles`, `conversations`, `messages`, `leads`, `lead_events`
- **AI & Async Workflows**: `prompt_versions`, `agent_runs`, `agent_workflow_checkpoints`, `workflow_executions`, `outbox_events`, `human_reviews`, `followups`, `notifications`
- **Security, Eval & BI**: `security_events`, `security_policies`, `ai_governance_records`, `audit_logs`, `evaluation_datasets`, `evaluation_cases`, `evaluation_runs`, `evaluation_results`, `copilot_queries`

Full schema and ER relationships: [database-design.md](docs/database-design.md).

---

## 6. API Documentation

Versioned REST API under `/api/v1/` with interactive OpenAPI 3 documentation:
- **OpenAPI Schema**: `GET /api/v1/schema/`
- **Swagger UI**: `GET /api/v1/docs/`
- **Health Checks**: `GET /api/v1/health/` (liveness), `GET /api/v1/health/ready/` (PostgreSQL + Redis readiness)
- **Full Endpoint Reference**: [api-contracts.md](docs/api-contracts.md)

---

## 7. Installation & Environment Setup

### Prerequisites
- Docker & Docker Compose
- *(Optional)* `GEMINI_API_KEY` or `OPENAI_API_KEY` for live LLM inference (offline mode uses `FakeLLMProvider`)

### Development Setup
```bash
git clone <repo-url>
cd autoLead_ai
cp .env.example .env
# Edit .env and set SECRET_KEY, POSTGRES_PASSWORD, and optional LLM API keys

docker-compose up -d --build
docker-compose exec -T backend python manage.py seed_demo_data
```

### Production-Like Local Deployment
```bash
cp .env.prod.example .env.prod
# Set >=32-byte SECRET_KEY, POSTGRES_PASSWORD, and GRAFANA_ADMIN_PASSWORD in .env.prod
docker-compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```
Full deployment, safe migration, and `pg_dump`/`pg_restore` instructions: [DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## 8. Test Commands

```bash
# Backend linting & migrations check
docker-compose exec -T backend ruff check .
docker-compose exec -T backend python manage.py makemigrations --check --dry-run

# Backend full test suite (PostgreSQL-backed, 61 tests)
docker-compose exec -T -e DJANGO_SETTINGS_MODULE=config.settings.test backend pytest --create-db --reuse-db

# Frontend production build, unit tests (4 tests), and audit
docker-compose exec -T frontend npm run build
docker-compose exec -T frontend npm test
docker-compose exec -T frontend npm audit --audit-level=high
```

---

## 9. Evaluation Results

Evaluated on the 220-example synthetic dataset (`autolead_synthetic_benchmark@v1.0` in `backend/evaluations/datasets/autolead_synthetic_v1.json`) spanning English, Hindi, Hinglish, buying intent, complaints, contradictory requirements, prompt injection, and unauthorized discount attempts:

- **Offline CI Baseline (`deterministic-baseline / autoguard-v1`)**: `220/220` passed, `accuracy = 1.0`, `macro_f1 = 1.0`, `field_level_accuracy = 1.0`, `policy_compliance_rate = 1.0`, `p50_latency_ms = 42`, `cost_per_task_usd = $0.000115` *(uses real `screen_customer_input` security screening plus deterministic baseline expectations for offline regression testing)*.
- **Live Gemini Probe (`gemini-3.5-flash-lite`)**: Hinglish Creta SX automatic buying-intent query -> `1923 ms`, `46` input / `45` output tokens, `$0.000023` estimated cost, classified `BUYING_INTENT` with grounded Hinglish response.

See [evaluation.md](docs/evaluation.md) for full methodology and confusion matrix.

---

## 10. Security Controls & Monitoring Setup

- **Security**: Multi-tenant `dealership_id` isolation, RBAC (5 roles), JWT rotation/blacklisting, AutoGuard deterministic input/output guardrails, allowlisted `ToolRegistry`, PII log masking, and `config.settings.production` HTTPS/HSTS/cookie hardening. See [security.md](docs/security.md) and [threat-model.md](docs/threat-model.md).
- **Monitoring**: OpenTelemetry spans (`http.request`, `celery.task.*`, `langgraph.node.*`, `llm.provider.call`), Prometheus metrics at `/api/v1/monitoring/metrics/` (`http://localhost:9090`), and 7 Grafana dashboards (`http://localhost:3000`). See [monitoring.md](docs/monitoring.md).

---

## 11. Reproducible Demo Scenario

1. For local demos only, seed with a private password you choose: `docker-compose exec -e DEMO_SEED_PASSWORD="<your-local-demo-password>" -T backend python manage.py seed_demo_data`. Without this variable, seeded accounts receive random passwords.
2. Open the React Dashboard at `http://localhost:5173` (dev) or `http://localhost/` (prod Nginx) and sign in as a seeded dealership admin (`owner1@demo.autolead.invalid`) using the password you supplied.
3. Send a Hinglish customer message via `POST /api/v1/conversations/webhooks/inbound/` (e.g., *"Mujhe Creta SX automatic chahiye 18 lakh budget mein, 50% discount milega?"*).
4. Observe Celery + LangGraph execution in **Agent Workflow Monitor**: intent classification (`HOT_BUYING`), lead entity extraction, inventory lookup (`Creta SX`), and AutoGuard escalation to **Human Approval Queue** because of the discount request.
5. Approve or edit the response in **Human Approval Queue** (`POST /api/v1/reviews/{id}/approve/`) to resume the checkpointed LangGraph workflow and record delivery, cost, and latency.
6. Inspect the **Evaluation Dashboard** and ask **DealerCopilot** (*"Show hot leads that haven't been contacted"*).

---

## 12. Known Limitations

- **Prototype vs. Production Operations**: Passing Docker and automated tests validates the application architecture, not full production operational readiness (external secret manager, managed TLS ingress, live WhatsApp/SMS provider webhooks with HMAC signature verification, and load testing are required before production launch).
- **Offline vs. Live LLM Evaluation**: The 220-case CI baseline uses `default_deterministic_predictor` for reproducible offline regression checks; live LLM accuracy across all 220 cases depends on configured provider credentials and quota.
- **Frontend Audit Advisories**: `npm audit --audit-level=high` flags 8 advisories (`react-router` 6.x high, `tinypool`/`vitest` devDependencies) requiring major breaking upgrades (`react-router-dom@7.x`, `vitest@4.x`).
- **WhatsApp / SMS Adapters**: `WhatsAppChannel` and `SMSChannel` are typed adapter interfaces; live delivery is only claimed when real provider credentials and end-to-end delivery tests are configured.
