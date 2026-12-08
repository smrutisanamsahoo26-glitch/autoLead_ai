# Seven-Day Development Execution Plan — AutoLead AI

This plan breaks the `[MVP]` prototype build into seven verifiable daily milestones, adhering strictly to the architectural rules and test-first discipline. `[FUTURE]` items (e.g., WhatsApp webhooks, pgvector semantic search, shadow A/B routing) are explicitly deferred until after Day 7.

---

## Day 1: Documentation, Architecture & Contracts (Milestone 01 — Current)
- **Scope**: SRS, Architecture & System Design, ER Diagram, Security & Tenant Isolation, ADR-001 to ADR-010, Development Plan.
- **Deliverables**: `docs/` directory committed on `docs/architecture-foundation`.
- **Verification**: All diagrams match proposed architecture; every critical requirement has an ID and acceptance criteria.

## Day 2: Project Skeleton, Docker Infrastructure & Core Django Models
- **Scope**:
  - Docker Compose (`postgres`, `redis`, `backend`, `celery_worker`, `celery_beat`, `prometheus`, `grafana`, `frontend`).
  - Django project setup, environment config, structured JSON logging with PII redaction.
  - Core models + migrations: `Dealership`, `User` (JWT + RBAC), `InventoryVehicle`, `Conversation`, `LeadProfile`, `ConversationMessage` (with idempotency constraint).
- **Dependencies**: Day 1 approved.
- **Verification**: `docker compose up` healthy; `makemigrations --check` passes; tenant isolation & idempotency model tests pass.

## Day 3: REST APIs, Inventory & Conversation Endpoints + Celery Plumbing
- **Scope**:
  - DRF serializers, JWT auth endpoints, tenant-scoped ViewSets for `InventoryVehicle`, `Conversation`, and `ConversationMessage`.
  - Async Celery task `process_inbound_message_task` wired with Redis broker, bounded timeouts, and idempotency guard.
- **Dependencies**: Day 2 models and migrations.
- **Verification**: API tests confirm `< 300 ms` `202 Accepted` response, duplicate `idempotency_key` deduplication, and `401`/`403` tenant/RBAC enforcement.

## Day 4: Model Intelligence & AutoGuard Foundation
- **Scope**:
  - `ai_engine/schemas/` Pydantic contracts.
  - `ai_engine/model_intelligence/`: `BaseLLMAdapter`, `MockLLMAdapter`, OpenAI/Gemini/Anthropic adapters, and Custom Model Router with bounded retries & fallbacks.
  - `ai_engine/autoguard/`: Prompt injection detector, output grounding validator, PII redactor, and `SecurityEvent` logging.
- **Dependencies**: Day 3 Celery plumbing.
- **Verification**: 100% offline `pytest` suite passing with `MockLLMAdapter` (injection tests, grounding rejection tests, fallback tests).

## Day 5: AutoLead Agent (LangGraph) & HumanLoop
- **Scope**:
  - `ai_engine/autolead_agent/`: LangGraph `StateGraph` supporting English, Hindi, and Hinglish, buying intent scoring, incremental `LeadProfile` extraction, and verified inventory lookup.
  - `backend/humanloop/`: `ApprovalRequest` model, approval/edit/reject APIs, and `ai_active` ↔ `human_handover` state transitions.
- **Dependencies**: Day 4 Model Intelligence & AutoGuard.
- **Verification**: End-to-end integration tests (API → Celery → LangGraph → PostgreSQL) for EN/HI/Hinglish leads, approval queue, and handover mode.

## Day 6: DealerCopilot, Model Evaluation & AgentOps Observability
- **Scope**:
  - `backend/copilot/` & `ai_engine/copilot/`: Allow-listed BI query intents + natural language summarization.
  - `EvaluationRun` golden dataset runner for EN/HI/Hinglish.
  - `backend/agentops/`: `WorkflowExecutionLog`, `LLMCallLog`, OpenTelemetry trace propagation, Prometheus `/metrics`, and Grafana dashboard JSONs.
- **Dependencies**: Day 5 AutoLead Agent & HumanLoop.
- **Verification**: `/metrics` returns Prometheus counters/histograms; evaluation runner produces scored report; DealerCopilot tests pass with tenant isolation.

## Day 7: React Frontend, End-to-End QA & Hardening
- **Scope**:
  - React + TypeScript + Vite + Tailwind + React Query + Recharts frontend:
    - Customer chat simulator / thread view
    - Salesperson HumanLoop approval & handover inbox
    - Owner DealerCopilot & KPI dashboard
    - Admin AgentOps & AutoGuard security view
  - Full regression test suite (`pytest` + frontend tests), linting, and documentation sync.
- **Dependencies**: Day 6 APIs and telemetry.
- **Verification**: Frontend tests pass; full backend + integration suite passes; clean Docker Compose boot verified.
