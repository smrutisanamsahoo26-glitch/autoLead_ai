# System Architecture — AutoLead AI

## 1. Architectural Overview & Principles

AutoLead AI follows a **modular monolith + asynchronous AI worker** architecture designed for strict data integrity, tenant isolation, observability, and safe LLM orchestration.

### Core Architectural Rules
1. **Django + DRF is the primary backend** owning authentication (JWT), RBAC, tenant isolation, REST APIs, and ORM persistence.
2. **PostgreSQL is the single source of truth** for conversations, lead profiles, inventory, approvals, security events, evaluations, and telemetry logs.
3. **Redis is ephemeral** — used strictly as the Celery message broker, result backend, and short-lived cache (never permanent conversation state).
4. **Zero blocking LLM calls in HTTP handlers** — inbound messages and BI/eval jobs are persisted in PostgreSQL and dispatched to **Celery** workers.
5. **AI orchestration lives in a dedicated `ai_engine/` package** decoupled from Django HTTP views, powered by **LangGraph** and **Pydantic** contracts.
6. **Verified-data grounding** — LLMs never execute raw SQL or invent inventory/pricing/discounts.

> [!NOTE]
> **Implementation Status:** Currently `[FUTURE/MVP TARGET]`. Milestone 01 establishes architecture and contracts; no application code is implemented yet.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["Client Layer (MVP & Future)"]
        WebUI["React + TypeScript + Vite UI\n(Tailwind, React Query, Recharts)"]
        ExtChan["Future: WhatsApp / SMS Webhooks"]
    end

    subgraph Backend["Django Backend Tier"]
        DRF["Django REST Framework API\n(JWT Auth, RBAC, Tenant Scoping)"]
        Repos["Service & Repository Layer\n(Tenant-Scoped ORM Access)"]
    end

    subgraph Async["Asynchronous Execution Tier"]
        Redis["Redis\n(Celery Broker & Ephemeral Cache)"]
        Celery["Celery Workers & Celery Beat\n(Bounded Retries, Timeouts)"]
    end

    subgraph AI["AI Engine (Separate Module)"]
        LangGraph["LangGraph Orchestrator\n(AutoLead Agent, AutoGuard, HumanLoop)"]
        Router["Model Intelligence\n(Custom Model Router & Provider Adapters)"]
        Copilot["DealerCopilot\n(Allow-Listed BI Query Mapper)"]
        LLMs["External / Mock LLM Providers\n(OpenAI, Anthropic, Gemini, Mock)"]
    end

    subgraph Data["Persistence Tier"]
        Postgres["PostgreSQL (+ Optional pgvector)\n(Single Source of Truth)"]
    end

    subgraph Ops["AgentOps Observability Tier"]
        OTel["OpenTelemetry Collector / SDK"]
        Prom["Prometheus Metrics"]
        Grafana["Grafana Dashboards"]
        Logs["Structured JSON Logs (PII-Redacted)"]
    end

    WebUI -->|HTTPS + JWT| DRF
    ExtChan -.->|Future Webhook| DRF
    DRF --> Repos
    Repos --> Postgres
    DRF -->|Enqueue Task| Redis
    Redis --> Celery
    Celery --> Repos
    Celery -->|Invoke Workflow| LangGraph
    Celery -->|Invoke BI| Copilot
    LangGraph --> Router
    Copilot --> Router
    Copilot -->|Read-Only Allow-Listed Queries| Repos
    Router --> LLMs
    DRF --> OTel
    Celery --> OTel
    LangGraph --> OTel
    DRF --> Prom
    Celery --> Prom
    Prom --> Grafana
    DRF --> Logs
    Celery --> Logs
```

---

## 3. Detailed Component Architecture Diagram

```mermaid
flowchart LR
    subgraph DjangoApp["Django Project (backend/)"]
        API_Auth["accounts/\nJWT, Users, Roles, Dealerships"]
        API_Inv["inventory/\nVerified Vehicles & Pricing"]
        API_Conv["conversations/\nThreads, Messages, Idempotency"]
        API_HL["humanloop/\nApprovals & Live Handover"]
        API_DC["copilot/\nBI Endpoints & KPI Aggregations"]
        API_Ops["agentops/\nTelemetry API & /metrics"]
    end

    subgraph AIEngine["AI Engine Package (ai_engine/)"]
        Guard["autoguard/\nInjection Detector, Output Grounding, PII Redactor"]
        Agent["autolead_agent/\nLangGraph StateGraph & Nodes"]
        MI["model_intelligence/\nRouter, Adapters, Evaluator"]
        Schemas["schemas/\nPydantic Input/Output Contracts"]
    end

    subgraph Worker["Celery Runtime"]
        Task_Msg["process_inbound_message_task"]
        Task_BI["run_dealercopilot_query_task"]
        Task_Eval["run_model_evaluation_task"]
        Beat["Celery Beat\n(Scheduled Evals & Cleanup)"]
    end

    API_Conv -->|Persist + Enqueue| Task_Msg
    API_DC -->|Enqueue| Task_BI
    Task_Msg --> Agent
    Task_BI --> MI
    Task_Eval --> MI
    Beat --> Task_Eval
    Agent --> Guard
    Agent --> MI
    Agent --> Schemas
    Agent -->|Verified Read| API_Inv
    Agent -->|Create Approval / Handover| API_HL
    Agent -->|Log Runs & Tokens| API_Ops
```

---

## 4. LangGraph Agent Workflow Diagram (AutoLead Agent)

Every inbound customer message processed by Celery executes a deterministic, stateful **LangGraph `StateGraph`** with strict AutoGuard checkpoints and HumanLoop routing:

```mermaid
stateDiagram-v2
    [*] --> LoadContext: Hydrate state from PostgreSQL

    LoadContext --> AutoGuardInput: Check prompt injection & PII
    AutoGuardInput --> SafeFallback: Injection / Unsafe Input Detected
    AutoGuardInput --> LanguageAndIntent: Clean Input

    LanguageAndIntent --> ExtractRequirements: Detect EN/HI/Hinglish + Buying Intent
    ExtractRequirements --> CheckHandoverPolicy: Update LeadProfile entities

    CheckHandoverPolicy --> TriggerHandover: Low confidence / Explicit human request / High-value escalation
    CheckHandoverPolicy --> QueryVerifiedInventory: AI-active & vehicle criteria present
    CheckHandoverPolicy --> GenerateResponse: General inquiry (no inventory search needed)

    QueryVerifiedInventory --> GenerateResponse: Attach verified PostgreSQL vehicles only

    GenerateResponse --> AutoGuardOutput: Validate grounding (prices, IDs, discounts)
    AutoGuardOutput --> SafeFallback: Grounding violation detected
    AutoGuardOutput --> HumanLoopCheck: Grounding passed

    HumanLoopCheck --> PendingApproval: Sensitive topic (discount, binding promise)
    HumanLoopCheck --> PersistAndDeliver: Safe to send automatically

    PendingApproval --> PersistTelemetry: Save draft in ApprovalRequest
    TriggerHandover --> PersistTelemetry: Transition conversation to human_handover
    SafeFallback --> PersistTelemetry: Save safe canned reply + SecurityEvent
    PersistAndDeliver --> PersistTelemetry: Save assistant message as sent

    PersistTelemetry --> [*]: Record WorkflowExecutionLog & LLMCallLog
```

---

## 5. Implemented vs. MVP vs. Future Scope

| Capability | Current (`[IMPLEMENTED]`) | Milestone 2–7 (`[MVP]`) | Post-Prototype (`[FUTURE]`) |
| :--- | :--- | :--- | :--- |
| **Core Backend & Auth** | None (Docs only) | Django + DRF, JWT, RBAC, Tenant Scoping | SSO / SAML, OAuth2 |
| **AutoLead Agent** | None | LangGraph EN/HI/Hinglish workflow, intent, extraction, verified inventory | Multi-channel (WhatsApp, Instagram, Voice) |
| **Model Intelligence** | None | Provider adapters (OpenAI/Gemini/Anthropic/Mock), Router, Golden Eval runner | Automated shadow A/B traffic splitting |
| **HumanLoop** | None | Approval queue, edit-and-approve, live handover/takeback | Real-time WebSocket push notifications |
| **AutoGuard** | None | Injection classifier/rules, grounding validator, PII log redaction | ML-based toxicity/adversarial classifier |
| **DealerCopilot** | None | Allow-listed BI query intents + Recharts KPI dashboard | Scheduled PDF/email executive digests |
| **AgentOps** | None | PostgreSQL logs, OpenTelemetry, Prometheus `/metrics`, Grafana | Alertmanager PagerDuty/Slack integration |
