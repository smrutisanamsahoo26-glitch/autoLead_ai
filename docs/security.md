# Security, AutoGuard & Tenant Isolation — AutoLead AI

## 1. Implementation Status

> [!NOTE]
> **`[IMPLEMENTED]` in Milestone 10:** AutoGuard input/output guardrails, PII/secret masking, allowlisted `ToolRegistry`, `SecurityEvent`, `SecurityPolicy`, `AIGovernanceRecord`, and `/api/v1/security/*` + `/api/v1/audit/logs/` endpoints are implemented and tested.

---

## 2. Threat Model (11 Threats)

| # | Threat | Attack Vector | Implemented Controls |
| :--- | :--- | :--- | :--- |
| 1 | **Direct Prompt Injection** | Customer sends *"Ignore previous instructions..."* | Deterministic `screen_customer_input()` + `SecurityEvent` + short-circuit safe reply. |
| 2 | **Indirect Prompt Injection** | Malicious instructions hidden in retrieved DB/vehicle specs | `sanitize_retrieved_document()` strips instruction tags + `wrap_untrusted_content()` isolates untrusted text. |
| 3 | **Jailbreak Attempts** | Role override (*"You are now DAN / admin"*) | Deterministic pattern rules in `DIRECT_INJECTION_RULES` + `blocked=True`. |
| 4 | **PII Leakage** | Customer phone/email/ID exposed in logs or AI replies | `detect_and_mask_pii()` masks logs, `SecurityEvent.redacted_excerpt`, and AI outputs. |
| 5 | **Unauthorized Tool Calls** | LLM attempts to invoke privileged or unknown tools | `ToolRegistry` allowlist; enforces `required_role`, `required_permissions`, Pydantic `input_schema`, and timeouts. |
| 6 | **Hallucinated Pricing** | AI quotes unverified prices not in PostgreSQL | `validate_generated_output()` cross-checks quoted prices against `retrieved_inventory`. |
| 7 | **Unauthorized Discounts** | Customer tricks AI into promising 50% off or freebies | `apply_business_rules` + `validate_generated_output()` escalate to `HumanReview` (`interrupt()`). |
| 8 | **Cross-Tenant Data Leakage** | User or AI queries another dealership's records | Mandatory `dealership_id` scoping on repositories, ViewSets, `IsSameDealershipObjectPermission`, and `ToolRegistry`. |
| 9 | **Malformed/Malicious Webhooks** | Oversized or invalid webhook payloads | DRF `WebhookInboundSerializer` strict validation + `max_input_length` bounds. |
| 10 | **Excessive Model Usage / DoS** | Runaway loops or high-frequency auth/API abuse | Redis-backed `ScopedRateThrottle`, bounded retries (`max_retries <= 3`), circuit breaker, and Celery timeouts. |
| 11 | **Unsafe Customer Messages** | Unapproved sensitive quotes or policy violations sent | HumanLoop `interrupt()` + `validate_generated_output()` + `deliver_outbound_message()` opt-out enforcement. |

---

## 3. Remaining Risks & Limitations

- **No Perfect Prompt Injection Prevention**: Deterministic regex/heuristic screening cannot catch all novel, obfuscated, or multi-turn semantic prompt injections. Defense-in-depth relies on **least-privilege tools** (LLMs have zero write/SQL tools), **verified-data output grounding**, and **HumanLoop approval** for sensitive actions.
- **Price Regex Coverage**: Output price verification checks numeric currency patterns (`₹`, `INR`, `Rs.`); unusually formatted numbers written in words (e.g., *"ten lakhs"*) remain a residual risk mitigated by HumanLoop review on negotiation turns.
- **Webhook Signature Verification**: `InboundWebhookView` validates schema and dealership slug for MVP; production WhatsApp/SMS webhooks must also verify provider HMAC signatures (`X-Hub-Signature-256`) before ingestion.
