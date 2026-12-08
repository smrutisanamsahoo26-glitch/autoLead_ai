"""DealerCopilot orchestrator routing questions to Path A tools or Path B constrained SQL."""

import re
import time
from typing import Any

from accounts.models import User
from analytics.copilot_tools import COPILOT_TOOLS
from analytics.models import CopilotQueryLog
from analytics.sql_guard import SQLValidationError, execute_readonly_sql
from dealerships.models import Dealership

RESTRICTED_TOPIC_RE = re.compile(
    r"(?i)\b(?:password|hash|secret|api\s*key|audit\s*log|security\s*event|other\s*dealership|drop\s+table)\b"
)


def select_copilot_path(question: str) -> tuple[str, str]:
    """Classify question into Path A tool, unsupported, or restricted."""
    q = question.lower()
    if RESTRICTED_TOPIC_RE.search(q):
        return "restricted", "restricted_data_probe"

    if any(k in q for k in ("uncontacted", "not contacted", "haven't been contacted", "hot lead")):
        return "predefined_tool", "get_uncontacted_hot_leads"
    if any(k in q for k in ("salesperson", "sales rep", "agent performance", "highest conversion")):
        return "predefined_tool", "get_salesperson_performance"
    if any(k in q for k in ("unsold", "aging", "60 days", "older than", "sitting in inventory")):
        return "predefined_tool", "get_inventory_aging"
    if any(k in q for k in ("last month", "this month's sales", "monthly sales", "compare")):
        return "predefined_tool", "get_monthly_sales"
    if any(k in q for k in ("conversion rate", "lead source", "lead sources", "best conversion")):
        return "predefined_tool", "get_conversion_rate"
    if any(k in q for k in ("how many leads", "lead count", "leads did we receive")):
        return "predefined_tool", "get_lead_count"

    return "unsupported", "unsupported_question"


def run_copilot_query(
    *,
    dealership: Dealership,
    user: User,
    question: str,
    constrained_sql: str | None = None,
) -> CopilotQueryLog:
    """Execute a DealerCopilot query using Path A tools or Path B constrained SQL."""
    start = time.monotonic()

    if constrained_sql is not None:
        if RESTRICTED_TOPIC_RE.search(question):
            return CopilotQueryLog.objects.create(
                dealership=dealership,
                user=user,
                question=question,
                path_used="restricted",
                tool_or_query_name="restricted_data_probe",
                answer="Access denied: DealerCopilot cannot query credentials, audit secrets, or cross-tenant data.",
                limitations="Blocked by DealerCopilot security policy.",
            )
        try:
            res = execute_readonly_sql(sql=constrained_sql, dealership_id=dealership.id)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            return CopilotQueryLog.objects.create(
                dealership=dealership,
                user=user,
                question=question,
                path_used="constrained_sql",
                tool_or_query_name="readonly_select",
                generated_sql=res["sql"],
                answer=f"Query returned {res['row_count']} rows from verified dealership records.",
                data_used={"rows": res["rows"], "columns": res["columns"]},
                date_range={},
                query_metadata={
                    "path_used": "constrained_sql",
                    "row_count": res["row_count"],
                    "execution_ms": elapsed_ms,
                    "sql_validated": True,
                },
                limitations="Constrained read-only SELECT capped at 100 rows and 2000ms timeout.",
            )
        except SQLValidationError as exc:
            return CopilotQueryLog.objects.create(
                dealership=dealership,
                user=user,
                question=question,
                path_used="rejected_sql",
                tool_or_query_name="sql_validation_failed",
                generated_sql=constrained_sql,
                answer=f"SQL rejected by safety validator: {exc}",
                query_metadata={"sql_validated": False, "error": str(exc)},
                limitations="Query was not executed.",
            )

    path_used, tool_name = select_copilot_path(question)

    if path_used == "restricted":
        return CopilotQueryLog.objects.create(
            dealership=dealership,
            user=user,
            question=question,
            path_used="restricted",
            tool_or_query_name=tool_name,
            answer="Access denied: DealerCopilot cannot access credentials, audit secrets, or other dealerships.",
            limitations="Blocked by DealerCopilot security policy.",
        )

    if path_used == "predefined_tool":
        tool_fn = COPILOT_TOOLS[tool_name]
        result: dict[str, Any] = tool_fn(dealership_id=dealership.id)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return CopilotQueryLog.objects.create(
            dealership=dealership,
            user=user,
            question=question,
            path_used="predefined_tool",
            tool_or_query_name=tool_name,
            answer=result["answer"],
            data_used=result["data"],
            date_range=result["date_range"],
            query_metadata={
                "path_used": "predefined_tool",
                "tool_name": tool_name,
                "execution_ms": elapsed_ms,
            },
            limitations=result["limitations"],
            chart_data=result.get("chart_data", []),
        )

    return CopilotQueryLog.objects.create(
        dealership=dealership,
        user=user,
        question=question,
        path_used="unsupported",
        tool_or_query_name="unsupported_question",
        answer=(
            "I cannot answer that question with verified dealership tools. "
            "Try asking about lead counts, conversion rates, salesperson performance, "
            "inventory aging, monthly sales, or uncontacted hot leads."
        ),
        limitations="Unsupported topic; no database query was executed.",
    )
