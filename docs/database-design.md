# Database Design — AutoLead AI

## 1. Persistence Principles

1. **PostgreSQL is the single source of truth** for all transactional, conversational, security, and telemetry data.
2. **Strict Tenant Isolation**: Every business and operational table (except global lookup/config if any) carries a non-null `dealership_id` foreign key.
3. **Django Migrations Only**: All schema changes must be authored and applied via Django migrations (`makemigrations` / `migrate`).
4. **Optional `pgvector`**: Semantic vehicle search may optionally use `pgvector` embeddings on `InventoryVehicle` (`[FUTURE]` or optional enhancement), while exact structured filtering on PostgreSQL columns remains primary for `[MVP]`.
5. **Idempotency**: `ConversationMessage` enforces a composite unique constraint on `(conversation_id, idempotency_key)`.

---

## 2. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    DEALERSHIP ||--o{ USER : employs
    DEALERSHIP ||--o{ INVENTORY_VEHICLE : stocks
    DEALERSHIP ||--o{ CONVERSATION : owns
    DEALERSHIP ||--o{ SECURITY_EVENT : logs
    DEALERSHIP ||--o{ WORKFLOW_EXECUTION_LOG : records
    DEALERSHIP ||--o{ EVALUATION_RUN : runs

    USER ||--o{ CONVERSATION : assigned_to
    USER ||--o{ APPROVAL_REQUEST : reviews

    CONVERSATION ||--|| LEAD_PROFILE : has
    CONVERSATION ||--o{ CONVERSATION_MESSAGE : contains
    CONVERSATION ||--o{ APPROVAL_REQUEST : triggers
    CONVERSATION ||--o{ WORKFLOW_EXECUTION_LOG : executes

    CONVERSATION_MESSAGE ||--o| APPROVAL_REQUEST : drafts

    WORKFLOW_EXECUTION_LOG ||--o{ LLM_CALL_LOG : includes

    DEALERSHIP {
        uuid id PK
        string name
        string slug UK
        string city
        string currency
        jsonb settings
        boolean is_active
        timestamp created_at
    }

    USER {
        uuid id PK
        uuid dealership_id FK
        string email UK
        string password_hash
        string role
        boolean is_active
        timestamp created_at
    }

    INVENTORY_VEHICLE {
        uuid id PK
        uuid dealership_id FK
        string vin UK
        string make
        string model
        string variant
        int year
        string body_type
        string fuel_type
        string transmission
        decimal listed_price
        string status
        jsonb specs
        timestamp updated_at
    }

    CONVERSATION {
        uuid id PK
        uuid dealership_id FK
        uuid assigned_user_id FK
        string customer_identifier
        string channel
        string mode
        string detected_language
        timestamp last_message_at
        timestamp created_at
    }

    LEAD_PROFILE {
        uuid id PK
        uuid dealership_id FK
        uuid conversation_id FK
        decimal budget_min
        decimal budget_max
        string preferred_body_type
        string preferred_fuel_type
        string preferred_transmission
        jsonb preferred_models
        float buying_intent_score
        string intent_label
        string timeline
        timestamp updated_at
    }

    CONVERSATION_MESSAGE {
        uuid id PK
        uuid dealership_id FK
        uuid conversation_id FK
        string idempotency_key
        string sender_role
        text content
        string status
        timestamp ai_processed_at
        timestamp created_at
    }

    APPROVAL_REQUEST {
        uuid id PK
        uuid dealership_id FK
        uuid conversation_id FK
        uuid message_id FK
        uuid reviewed_by_id FK
        text drafted_response
        text approved_response
        string reason
        string status
        timestamp reviewed_at
        timestamp created_at
    }

    SECURITY_EVENT {
        uuid id PK
        uuid dealership_id FK
        uuid conversation_id FK
        string event_type
        string severity
        text redacted_excerpt
        jsonb metadata
        timestamp created_at
    }

    WORKFLOW_EXECUTION_LOG {
        uuid id PK
        uuid dealership_id FK
        uuid conversation_id FK
        string trace_id
        string workflow_name
        string status
        int total_latency_ms
        boolean fallback_used
        string error_code
        timestamp created_at
    }

    LLM_CALL_LOG {
        uuid id PK
        uuid dealership_id FK
        uuid workflow_execution_id FK
        string task_type
        string provider
        string model_name
        int prompt_tokens
        int completion_tokens
        decimal estimated_cost_usd
        int latency_ms
        string status
        timestamp created_at
    }

    EVALUATION_RUN {
        uuid id PK
        uuid dealership_id FK
        string dataset_version
        string model_policy
        float intent_accuracy
        float entity_match_score
        float grounding_pass_rate
        int p95_latency_ms
        jsonb details
        timestamp created_at
    }
```

---

## 3. Key Indexing & Constraint Strategy

| Table | Index / Constraint | Purpose |
| :--- | :--- | :--- |
| `conversation_message` | `UNIQUE (conversation_id, idempotency_key)` | Guarantees idempotent inbound message ingestion |
| `conversation_message` | `INDEX (dealership_id, conversation_id, created_at)` | Fast paginated history loading for LangGraph & UI |
| `inventory_vehicle` | `INDEX (dealership_id, status, body_type, fuel_type, listed_price)` | Fast verified inventory filtering |
| `inventory_vehicle` | `UNIQUE (dealership_id, vin)` | Prevents duplicate VINs within a dealership |
| `conversation` | `INDEX (dealership_id, mode, last_message_at DESC)` | Salesperson & HumanLoop inbox sorting |
| `approval_request` | `INDEX (dealership_id, status, created_at)` | Pending approval queue lookup |
| `workflow_execution_log` | `INDEX (dealership_id, trace_id)` | End-to-end AgentOps trace correlation |
| `security_event` | `INDEX (dealership_id, severity, created_at DESC)` | AutoGuard security audit timeline |
