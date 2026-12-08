# API Contracts (v1) — AutoLead AI

Base URL: `/api/v1/`  
OpenAPI Schema: `GET /api/v1/schema/`  
Swagger UI: `GET /api/v1/docs/`

## Standard Error Envelope

All errors are normalized by `centralized_exception_handler`:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request failed.",
    "details": {"field": ["Error detail"]},
    "trace_id": "uuid"
  }
}
```

Common error statuses: `400 Bad Request` (validation), `401 Unauthorized` (missing/invalid/expired JWT), `403 Forbidden` (insufficient role or cross-dealership attempt), `404 Not Found` (missing or out-of-tenant object), `429 Too Many Requests` (rate limit).

---

## A. Customers

| Method & Path | Auth | Permissions | Request Schema | Response Schema | Error Cases |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/v1/customers/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `preferred_language`, `city`, `search`, `ordering`, `page`, `page_size` | `200` Paginated list of `Customer` | `401`, `403` |
| `POST /api/v1/customers/` | JWT | `IsSalesAgentOrAbove` | `{full_name, phone, email?, preferred_language?, city?, metadata?, dealership_id?}` | `201` `Customer` | `400` duplicate phone, `401`, `403` cross-tenant `dealership_id` |
| `GET /api/v1/customers/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | — | `200` `Customer` | `401`, `403`, `404` |
| `PATCH /api/v1/customers/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | Partial `Customer` fields | `200` `Customer` | `400` duplicate phone, `401`, `403`, `404` |

---

## B. Conversations & Messages

| Method & Path | Auth | Permissions | Request Schema | Response Schema | Error Cases |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/v1/conversations/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `mode`, `channel`, `detected_language`, `assigned_to`, `search`, `ordering`, `page` | `200` Paginated `Conversation` list | `401`, `403` |
| `POST /api/v1/conversations/` | JWT | `IsSalesAgentOrAbove` | `{customer_id, assigned_to_id?, channel?, detected_language?, metadata?}` | `201` `Conversation` | `400` invalid customer/assignee, `401`, `403` |
| `GET /api/v1/conversations/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | — | `200` `Conversation` | `401`, `403`, `404` |
| `GET /api/v1/conversations/{id}/messages/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | Query: `page`, `page_size` | `200` Paginated `Message` list | `401`, `403`, `404` |
| `POST /api/v1/conversations/{id}/messages/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | `{sender_type, idempotency_key, content, metadata?}` | `201` new `Message` or `200` existing `Message` on duplicate `idempotency_key` | `400` missing/invalid fields, `401`, `403`, `404` |

---

## C. Leads & Lead Events

| Method & Path | Auth | Permissions | Request Schema | Response Schema | Error Cases |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/v1/leads/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `status`, `intent_label`, `preferred_body_type`, `preferred_fuel_type`, `search`, `ordering`, `page` | `200` Paginated `Lead` list | `401`, `403` |
| `POST /api/v1/leads/` | JWT | `IsSalesAgentOrAbove` | `{customer_id, conversation_id?, assigned_to_id?, status?, intent_label?, buying_intent_score?, budget_min?, budget_max?, ...}` | `201` `Lead` (also creates `LeadEvent` `created`) | `400` invalid score/budget/customer, `401`, `403` |
| `GET /api/v1/leads/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | — | `200` `Lead` | `401`, `403`, `404` |
| `PATCH /api/v1/leads/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | Partial `Lead` fields | `200` `Lead` (emits `LeadEvent` on status/assignee/intent change) | `400`, `401`, `403`, `404` |
| `GET /api/v1/leads/{id}/events/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | Query: `page`, `page_size` | `200` Paginated `LeadEvent` list | `401`, `403`, `404` |

---

## D. Inventory

| Method & Path | Auth | Permissions | Request Schema | Response Schema | Error Cases |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/v1/inventory/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `status`, `body_type`, `fuel_type`, `transmission`, `make`, `search`, `ordering`, `page` | `200` Paginated `InventoryVehicle` list | `401`, `403` |
| `POST /api/v1/inventory/` | JWT | `IsSalesManagerOrAbove` | `{vin, make, model, variant?, year, body_type, fuel_type, transmission, listed_price, min_acceptable_price?, status?, specs?}` | `201` `InventoryVehicle` | `400` duplicate VIN / invalid price, `401`, `403` (`SALES_AGENT` forbidden) |
| `GET /api/v1/inventory/{id}/` | JWT | `IsSalesAgentOrAbove`, `IsSameDealershipObjectPermission` | — | `200` `InventoryVehicle` | `401`, `403`, `404` |
| `PATCH /api/v1/inventory/{id}/` | JWT | `IsSalesManagerOrAbove`, `IsSameDealershipObjectPermission` | Partial `InventoryVehicle` fields | `200` `InventoryVehicle` | `400`, `401`, `403`, `404` |
| `GET /api/v1/inventory/search/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `q`, `body_type`, `fuel_type`, `transmission`, `min_price`, `max_price`, `status` | `200` Paginated matching `InventoryVehicle` list | `400` invalid decimal price, `401`, `403` |

---

## E. Dashboard Analytics

| Method & Path | Auth | Permissions | Request Schema | Response Schema | Error Cases |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET /api/v1/dashboard/summary/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `dealership_id` (`SUPER_ADMIN` only) | `200` `{dealership_id, total_customers, available_inventory, conversations, leads, pending_human_reviews}` | `401`, `403` cross-tenant |
| `GET /api/v1/dashboard/leads/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `dealership_id` (`SUPER_ADMIN` only) | `200` `{dealership_id, by_status, by_intent_label}` | `401`, `403` |
| `GET /api/v1/dashboard/conversions/` | JWT | `IsSalesAgentOrAbove` (tenant-scoped) | Query: `dealership_id` (`SUPER_ADMIN` only) | `200` `{dealership_id, total_leads, won_leads, lost_leads, qualified_leads, conversion_rate_percent, avg_buying_intent_score}` | `401`, `403` |
