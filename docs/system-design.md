# System Design & API Boundaries — AutoLead AI

## 1. Boundary Philosophy

AutoLead AI enforces strict separation between three execution layers:
1. **Django REST Framework (HTTP Boundary)**: Validates external requests using **DRF Serializers**, authenticates via JWT, enforces `dealership_id` tenant scoping, persists state to PostgreSQL, and dispatches async work.
2. **Celery (Async Execution Boundary)**: Receives lightweight task IDs (never huge raw payloads), loads authoritative state from PostgreSQL, invokes the AI engine with bounded timeouts/retries, and persists outcomes back to PostgreSQL.
3. **LangGraph / AI Engine (AI Orchestration Boundary)**: Pure Python module (`ai_engine/`) with **no direct HTTP or raw SQL access**. Communicates strictly via **Pydantic** input/output contracts and injected read-only repository interfaces.

---

## 2. Boundary Contracts: Django ↔ Celery ↔ LangGraph

### 2.1 Inbound Message Processing Flow

```mermaid
sequenceDiagram
    autonumber
    actor Customer
    participant DRF as Django REST API
    participant PG as PostgreSQL
    participant Redis as Redis Broker
    participant Celery as Celery Worker
    participant LG as LangGraph Engine
    participant LLM as Model Router / LLM

    Customer->>DRF: POST /api/v1/conversations/{id}/messages/ (with idempotency_key)
    DRF->>PG: Check (conversation_id, idempotency_key)
    alt Duplicate idempotency_key
        PG-->>DRF: Existing Message record
        DRF-->>Customer: 200 OK (existing message, no new task)
    else New message
        DRF->>PG: Insert Message (role=customer, status=received)
        DRF->>Redis: Enqueue process_inbound_message_task(message_id, dealership_id, trace_id)
        DRF-->>Customer: 202 Accepted (message_id, task_id)
    end

    Redis->>Celery: Deliver task
    Celery->>PG: Load Conversation, LeadProfile, recent Messages (tenant-scoped)
    alt Conversation mode == human_handover
        Celery-->>PG: Skip AI reply; notify assigned salesperson
    else Conversation mode == ai_active
        Celery->>LG: invoke(AgentWorkflowInput)
        LG->>LLM: AutoGuard -> Intent -> Extraction -> Response (via Model Router)
        LLM-->>LG: Validated Pydantic outputs + token/latency metadata
        LG-->>Celery: AgentWorkflowOutput (validated Pydantic)
        Celery->>PG: Atomic transaction: update LeadProfile, save Message or ApprovalRequest, save WorkflowExecutionLog & LLMCallLog
    end
```

### 2.2 Pydantic Contracts (`ai_engine/schemas/`)

#### `AgentWorkflowInput` (Celery → LangGraph)
```python
class AgentWorkflowInput(BaseModel):
    trace_id: str
    dealership_id: UUID
    conversation_id: UUID
    message_id: UUID
    customer_message: str
    conversation_history: list[HistoryTurn]  # Bounded last N turns
    current_lead_profile: LeadProfileSnapshot
    dealership_context: DealershipContext  # Name, city, currency, policies
```

#### `AgentWorkflowOutput` (LangGraph → Celery)
```python
class AgentWorkflowOutput(BaseModel):
    detected_language: Literal["en", "hi", "hinglish", "other"]
    intent: IntentClassification  # intent_label, confidence, buying_intent_score
    extracted_requirements: ExtractedRequirements
    recommended_vehicle_ids: list[UUID]
    response_text: str
    delivery_action: Literal["send_immediately", "pending_approval", "human_handover", "blocked_security"]
    security_flags: list[SecurityFlag]
    handover_reason: str | None = None
    telemetry: WorkflowTelemetry  # total_latency_ms, llm_calls[], fallback_used
```

---

## 3. Idempotency, Retries, Timeouts, and Fallbacks

### 3.1 Idempotency
- **Inbound Messages**: Unique constraint on `(conversation_id, idempotency_key)` in PostgreSQL. Retried webhooks or double-clicks return the existing message without re-enqueuing Celery.
- **Celery Tasks**: Tasks check whether `Message.ai_processed_at` is already set before invoking LangGraph, preventing duplicate AI replies if a Celery worker crashes after DB commit and Redis redelivers the task.

### 3.2 Timeouts & Bounded Retries
- **HTTP Request Timeout**: Target `< 300 ms` (no LLM calls in request path).
- **LLM Provider Timeout**: `15s` for classification/extraction tiers; `25s` for response generation.
- **Provider Retries**: Maximum `2` retries with exponential backoff (`1s`, `2s`) for transient `429`/`5xx`/timeout errors.
- **Celery Task Soft/Hard Timeouts**: `soft_time_limit = 60s`, `time_limit = 75s`.

### 3.3 Safe Fallbacks
If primary and fallback LLM providers both fail or time out:
1. Model Router returns a deterministic fallback signal.
2. LangGraph emits a polite, language-appropriate fallback message (e.g., *"Thank you for your message. A dealership specialist will respond shortly."*) and sets `delivery_action = "human_handover"`.
3. `WorkflowExecutionLog` records `status = "fallback"` and the underlying error category (with secrets redacted).

---

## 4. Module-by-Module System Design

### 4.1 AutoLead Agent (`ai_engine/autolead_agent/`)
- **StateGraph Nodes**:
  1. `autoguard_input_node`: Screens for prompt injection and unsafe instructions.
  2. `intent_language_node`: Classifies language (`en`, `hi`, `hinglish`) and buying intent (`0.0`–`1.0`).
  3. `extraction_node`: Extracts structured vehicle preferences (`budget_min`, `budget_max`, `fuel_type`, `transmission`, `body_type`, `preferred_models`, `timeline`).
  4. `inventory_lookup_node`: Calls read-only `InventoryRepository.search_verified_vehicles(dealership_id, criteria)` — strictly tenant-scoped.
  5. `response_generator_node`: Generates response grounded in retrieved `InventoryVehicle` records.
  6. `autoguard_output_node`: Verifies no ungrounded vehicle IDs, prices, or unauthorized discounts appear.
  7. `humanloop_router_node`: Routes to `pending_approval`, `human_handover`, or `send_immediately`.

### 4.2 Model Intelligence (`ai_engine/model_intelligence/`)
- **Provider Adapters**: Common `BaseLLMAdapter` interface (`generate_structured`, `generate_text`) implemented for OpenAI, Anthropic, Google Gemini, and `MockLLMAdapter` (deterministic offline testing).
- **Custom Model Router**: Maps `(task_type, tenant_tier)` → `(primary_model, fallback_model)` and tracks per-call latency, token usage, and estimated cost.
- **Evaluator**: Offline CLI/Celery runner that executes golden test cases (`en`, `hi`, `hinglish`) and persists `EvaluationRun` metrics (intent accuracy, entity match, grounding pass rate, p95 latency).

### 4.3 HumanLoop (`backend/humanloop/`)
- **Approval Queue**: Stores AI-drafted replies requiring human sign-off (`ApprovalRequest`). Salesperson/Owner can `approve`, `edit_and_approve`, or `reject`.
- **Handover State Machine**: `ai_active` ↔ `pending_approval` ↔ `human_handover` → `closed`.

### 4.4 AutoGuard (`ai_engine/autoguard/`)
- **Input Guard**: Pattern + heuristic + optional lightweight classifier for prompt injection, system-prompt leakage, and role hijacking.
- **Output Grounding Guard**: Cross-checks any price/model/discount assertions against the retrieved `verified_vehicles` context.
- **PII Redactor**: Regex/field-based scrubber applied to all structured logs and OTel attributes.

### 4.5 DealerCopilot (`backend/copilot/` + `ai_engine/copilot/`)
- **Allow-Listed Analytics**: Natural language questions are classified into a finite set of parameterized BI intents (e.g., `top_requested_models`, `lead_funnel_summary`, `approval_queue_backlog`, `inventory_demand_gap`, `ai_cost_summary`).
- **Zero Raw SQL**: Each intent maps to a pre-written, tenant-scoped Django ORM aggregation. An LLM only summarizes the verified JSON result.

### 4.6 AgentOps (`backend/agentops/`)
- **Database Telemetry**: `WorkflowExecutionLog` and `LLMCallLog` per run/call.
- **Prometheus**: `django-prometheus` + custom `Counter`/`Histogram` metrics (`autolead_llm_requests_total`, `autolead_llm_latency_seconds`, `autolead_llm_tokens_total`, `autolead_celery_task_failures_total`).
- **OpenTelemetry**: Propagates `trace_id` from Django HTTP middleware → Celery task headers → LangGraph spans.
