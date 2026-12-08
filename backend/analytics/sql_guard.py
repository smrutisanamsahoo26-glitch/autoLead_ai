"""Constrained Text-to-SQL validator and read-only PostgreSQL executor."""

import re
from typing import Any
import uuid

from django.db import connection, transaction


class SQLValidationError(Exception):
    """Raised when a generated SQL query violates DealerCopilot safety constraints."""


ALLOWED_TABLES: dict[str, set[str]] = {
    "leads": {
        "id",
        "dealership_id",
        "status",
        "intent_label",
        "buying_intent_score",
        "budget_min",
        "budget_max",
        "preferred_body_type",
        "preferred_fuel_type",
        "preferred_transmission",
        "created_at",
    },
    "inventory_vehicles": {
        "id",
        "dealership_id",
        "make",
        "model",
        "variant",
        "year",
        "body_type",
        "fuel_type",
        "transmission",
        "listed_price",
        "status",
        "created_at",
    },
    "customers": {
        "id",
        "dealership_id",
        "preferred_language",
        "city",
        "opted_out",
        "created_at",
    },
    "conversations": {
        "id",
        "dealership_id",
        "channel",
        "mode",
        "detected_language",
        "last_message_at",
        "created_at",
    },
}

FORBIDDEN_KEYWORDS_RE = re.compile(
    r"(?i)\b(?:insert|update|delete|drop|alter|truncate|create|grant|revoke|"
    r"copy|execute|exec|union|into|pg_sleep|information_schema|pg_catalog|"
    r"users|audit_logs|security_events|outbox_events|token_blacklist|django_|auth_)\b"
)
COMMENT_OR_STACK_RE = re.compile(r";|--|/\*|\*/")
FROM_TABLE_RE = re.compile(r"(?i)\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)")
LIMIT_RE = re.compile(r"(?i)\blimit\s+(\d+)\b")


def validate_constrained_sql(sql: str) -> str:
    """Validate that SQL is a single SELECT on allowlisted tables with dealership_id filter and LIMIT."""
    cleaned = sql.strip()
    if not cleaned:
        raise SQLValidationError("SQL query cannot be empty.")

    if COMMENT_OR_STACK_RE.search(cleaned):
        raise SQLValidationError("Comments and multi-statement stacking are forbidden.")

    if not re.match(r"(?i)^select\b", cleaned):
        raise SQLValidationError("Only SELECT queries are permitted.")

    if re.search(r"(?i)\bselect\s+\*", cleaned):
        raise SQLValidationError("SELECT * is forbidden; specify allowlisted columns.")

    if FORBIDDEN_KEYWORDS_RE.search(cleaned):
        raise SQLValidationError("Query references a forbidden SQL keyword or restricted table.")

    tables = FROM_TABLE_RE.findall(cleaned)
    if not tables:
        raise SQLValidationError("Query must specify a valid FROM table.")

    for tbl in tables:
        if tbl.lower() not in ALLOWED_TABLES:
            raise SQLValidationError(f"Table '{tbl}' is not in the DealerCopilot allowlist.")

    if not re.search(r"(?i)\bdealership_id\s*=\s*%\(dealership_id\)s", cleaned):
        raise SQLValidationError("Query must filter by dealership_id = %(dealership_id)s.")

    limit_match = LIMIT_RE.search(cleaned)
    if not limit_match:
        cleaned = f"{cleaned} LIMIT 100"
    elif int(limit_match.group(1)) > 100:
        raise SQLValidationError("LIMIT cannot exceed 100 rows.")

    return cleaned


@transaction.atomic
def execute_readonly_sql(
    *,
    sql: str,
    dealership_id: uuid.UUID,
    timeout_ms: int = 2000,
) -> dict[str, Any]:
    """Validate and execute constrained SELECT SQL in a read-only PostgreSQL transaction."""
    safe_sql = validate_constrained_sql(sql)
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL TRANSACTION READ ONLY")
        cursor.execute(f"SET LOCAL statement_timeout = '{int(timeout_ms)}ms'")
        cursor.execute(safe_sql, {"dealership_id": str(dealership_id)})
        columns = [col[0] for col in (cursor.description or [])]
        raw_rows = cursor.fetchall()

    rows = [
        {col: (str(val) if not isinstance(val, (int, float, bool, type(None))) else val) for col, val in zip(columns, row, strict=True)}
        for row in raw_rows
    ]
    return {"sql": safe_sql, "columns": columns, "rows": rows, "row_count": len(rows)}
