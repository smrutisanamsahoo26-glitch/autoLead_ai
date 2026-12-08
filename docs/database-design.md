# Database Design — AutoLead AI

## 1. Implementation Status

> [!NOTE]
> **`[IMPLEMENTED]` in Milestone 03:** All 18 domain models, UUID primary keys, timezone-aware timestamps, decimal financial fields, tenant isolation (`dealership_id`), idempotency constraints, indexes, initial PostgreSQL migrations (`0001_initial.py`), and `seed_demo_data` management command are implemented and verified against PostgreSQL 16.

---

## 2. Persistence Principles

1. **PostgreSQL is the single source of truth** for all transactional, conversational, lead, inventory, evaluation, audit, and telemetry data.
2. **UUID Primary Keys**: Every model uses `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`.
3. **Strict Tenant Isolation**: Business entities inherit from `TenantScopedModel` (`dealership` FK + `objects.for_dealership(dealership_id)` manager).
4. **Django Migrations Only**: All schema changes are authored and applied via Django migrations.
5. **Idempotency**: `Message` enforces a composite unique constraint on `(conversation, idempotency_key)`.

---

## 3. Complete Model Inventory (18 Models)

| # | Model | App | Table Name | Tenant-Scoped | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `Dealership` | `dealerships` | `dealerships` | Root Tenant | Dealership tenant configuration & currency |
| 2 | `User` | `accounts` | `users` | `dealership` (nullable for admin) | Custom email-auth user with RBAC role |
| 3 | `Customer` | `customers` | `customers` | `dealership` | Prospective/existing customer profile |
| 4 | `Conversation` | `conversations` | `conversations` | `dealership` | Multi-channel thread & HumanLoop mode |
| 5 | `Message` | `conversations` | `messages` | `dealership` | Thread messages with `idempotency_key` |
| 6 | `Lead` | `leads` | `leads` | `dealership` | Structured vehicle requirements & intent score |
| 7 | `LeadEvent` | `leads` | `lead_events` | `dealership` | Immutable lead lifecycle event log |
| 8 | `FollowUp` | `leads` | `follow_ups` | `dealership` | Scheduled salesperson follow-ups |
| 9 | `InventoryVehicle` | `inventory` | `inventory_vehicles` | `dealership` | Verified vehicles & decimal pricing |
| 10 | `PromptVersion` | `agents` | `prompt_versions` | Optional `dealership` | Versioned system prompts & model policies |
| 11 | `AgentRun` | `agents` | `agent_runs` | `dealership` | LangGraph workflow execution & trace ID |
| 12 | `ModelCall` | `agents` | `model_calls` | `dealership` | Per-LLM call tokens, cost (USD), latency |
| 13 | `HumanReview` | `agents` | `human_reviews` | `dealership` | Approval queue for sensitive AI drafts |
| 14 | `EvaluationDataset` | `evaluations` | `evaluation_datasets` | Optional `dealership` | Versioned golden datasets |
| 15 | `EvaluationCase` | `evaluations` | `evaluation_cases` | Via `dataset` | Multilingual & adversarial test cases |
| 16 | `EvaluationResult` | `evaluations` | `evaluation_results` | Optional `dealership` | Scored model evaluation outputs |
| 17 | `AuditLog` | `audit` | `audit_logs` | Optional `dealership` | Security & operational audit trail |
| 18 | `Notification` | `monitoring` | `notifications` | `dealership` | Staff alerts for reviews, handovers, security |

---

## 4. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    DEALERSHIP ||--o{ USER : employs
    DEALERSHIP ||--o{ CUSTOMER : owns
    DEALERSHIP ||--o{ INVENTORY_VEHICLE : stocks
    DEALERSHIP ||--o{ CONVERSATION : owns
    DEALERSHIP ||--o{ LEAD : tracks
    DEALERSHIP ||--o{ AGENT_RUN : records
    DEALERSHIP ||--o{ HUMAN_REVIEW : reviews
    DEALERSHIP ||--o{ AUDIT_LOG : logs
    DEALERSHIP ||--o{ NOTIFICATION : sends

    CUSTOMER ||--o{ CONVERSATION : initiates
    CUSTOMER ||--o{ LEAD : generates

    USER ||--o{ CONVERSATION : assigned_to
    USER ||--o{ LEAD : assigned_to
    USER ||--o{ FOLLOW_UP : assigned_to
    USER ||--o{ HUMAN_REVIEW : reviews
    USER ||--o{ NOTIFICATION : receives

    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ LEAD : informs
    CONVERSATION ||--o{ AGENT_RUN : triggers
    CONVERSATION ||--o{ HUMAN_REVIEW : requires

    LEAD ||--o{ LEAD_EVENT : logs
    LEAD ||--o{ FOLLOW_UP : schedules

    PROMPT_VERSION ||--o{ AGENT_RUN : configures
    PROMPT_VERSION ||--o{ MODEL_CALL : versions
    PROMPT_VERSION ||--o{ EVALUATION_RESULT : tested_in

    AGENT_RUN ||--o{ MODEL_CALL : executes
    AGENT_RUN ||--o{ HUMAN_REVIEW : produces

    EVALUATION_DATASET ||--o{ EVALUATION_CASE : contains
    EVALUATION_DATASET ||--o{ EVALUATION_RESULT : scores
    EVALUATION_CASE ||--o{ EVALUATION_RESULT : evaluated_by
```

---

## 5. Key Constraints & Indexes

| Table | Constraint / Index | Type | Purpose |
| :--- | :--- | :--- | :--- |
| `dealerships` | `slug` | Unique | Tenant slug uniqueness |
| `users` | `email` | Unique | Email-based login |
| `users` | `(dealership, role, is_active)` | Index | Active staff lookup by role |
| `customers` | `uq_customer_dealership_phone` | Unique | Deduplicate customer phone per dealership |
| `inventory_vehicles` | `uq_inventory_dealership_vin` | Unique | Prevent duplicate VINs within a dealership |
| `inventory_vehicles` | `idx_inv_search` `(dealership, status, body_type, fuel_type, listed_price)` | Index | Fast verified inventory filtering |
| `conversations` | `idx_conv_inbox` `(dealership, mode, -last_message_at)` | Index | Salesperson inbox & handover sorting |
| `messages` | `uq_message_conv_idempotency` `(conversation, idempotency_key)` | Unique | Idempotent inbound message ingestion |
| `messages` | `idx_msg_history` `(dealership, conversation, created_at)` | Index | Ordered conversation history loading |
| `leads` | `idx_lead_funnel` `(dealership, status, -buying_intent_score)` | Index | Lead funnel & priority sorting |
| `prompt_versions` | `uq_prompt_dealership_name_ver` `(dealership, name, version)` | Unique | Reproducible prompt versioning |
| `agent_runs` | `(dealership, trace_id)` & `(dealership, status, -created_at)` | Index | Trace correlation & run monitoring |
| `human_reviews` | `(dealership, status, created_at)` | Index | Pending approval queue |
| `notifications` | `(dealership, recipient, is_read, -created_at)` | Index | Unread staff notification feed |
