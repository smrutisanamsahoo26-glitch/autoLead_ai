"""Path A: Predefined, tenant-scoped business intelligence tools for DealerCopilot."""

from datetime import timedelta
from decimal import Decimal
from typing import Any
import uuid

from django.db.models import Count, Q
from django.utils import timezone

from conversations.models import MessageSenderType
from inventory.models import InventoryVehicle, VehicleStatus
from leads.models import Lead, LeadStatus


def get_lead_count(*, dealership_id: uuid.UUID, days: int = 30) -> dict[str, Any]:
    """Return lead count and status breakdown for the past N days."""
    now = timezone.now()
    since = now - timedelta(days=days)
    qs = Lead.objects.filter(dealership_id=dealership_id, created_at__gte=since)
    total = qs.count()
    by_status = list(qs.values("status").annotate(count=Count("id")).order_by("-count"))
    return {
        "tool": "get_lead_count",
        "date_range": {"start": since.isoformat(), "end": now.isoformat(), "days": days},
        "data": {"total_leads": total, "by_status": by_status},
        "chart_data": [{"label": r["status"], "value": r["count"]} for r in by_status],
        "answer": f"Your dealership received {total} leads in the last {days} days.",
        "limitations": f"Includes leads created in the last {days} days for your dealership only.",
    }


def get_conversion_rate(*, dealership_id: uuid.UUID, days: int = 30) -> dict[str, Any]:
    """Return overall conversion rate and breakdown by conversation channel/source."""
    now = timezone.now()
    since = now - timedelta(days=days)
    qs = Lead.objects.filter(dealership_id=dealership_id, created_at__gte=since)
    total = qs.count()
    won = qs.filter(status=LeadStatus.WON).count()
    rate = round((won / total) * 100, 2) if total > 0 else 0.0

    by_source = list(
        qs.values("conversation__channel")
        .annotate(
            total=Count("id"),
            won=Count("id", filter=Q(status=LeadStatus.WON)),
        )
        .order_by("-won", "-total")
    )
    source_rows = []
    for row in by_source:
        src = row["conversation__channel"] or "direct"
        t = row["total"]
        w = row["won"]
        source_rows.append(
            {
                "source": src,
                "total_leads": t,
                "won_leads": w,
                "conversion_rate_percent": round((w / t) * 100, 2) if t > 0 else 0.0,
            }
        )

    return {
        "tool": "get_conversion_rate",
        "date_range": {"start": since.isoformat(), "end": now.isoformat(), "days": days},
        "data": {
            "total_leads": total,
            "won_leads": won,
            "conversion_rate_percent": rate,
            "by_source": source_rows,
        },
        "chart_data": [
            {"label": r["source"], "value": r["conversion_rate_percent"]} for r in source_rows
        ],
        "answer": (
            f"Overall conversion rate is {rate}% ({won} won out of {total} leads) "
            f"over the last {days} days."
        ),
        "limitations": "Conversion is measured by leads currently in status 'won'.",
    }


def get_salesperson_performance(*, dealership_id: uuid.UUID, days: int = 30) -> dict[str, Any]:
    """Return per-salesperson lead volume and conversion rate."""
    now = timezone.now()
    since = now - timedelta(days=days)
    rows = list(
        Lead.objects.filter(
            dealership_id=dealership_id,
            created_at__gte=since,
            assigned_to__isnull=False,
        )
        .values("assigned_to__id", "assigned_to__full_name")
        .annotate(
            total_leads=Count("id"),
            won_leads=Count("id", filter=Q(status=LeadStatus.WON)),
        )
    )
    perf = []
    for r in rows:
        t = r["total_leads"]
        w = r["won_leads"]
        perf.append(
            {
                "salesperson_id": str(r["assigned_to__id"]),
                "salesperson_name": r["assigned_to__full_name"],
                "total_leads": t,
                "won_leads": w,
                "conversion_rate_percent": round((w / t) * 100, 2) if t > 0 else 0.0,
            }
        )
    perf.sort(key=lambda x: (x["conversion_rate_percent"], x["won_leads"]), reverse=True)
    top_msg = (
        f"Top performer is {perf[0]['salesperson_name']} at {perf[0]['conversion_rate_percent']}% conversion."
        if perf
        else "No assigned leads found in this period."
    )
    return {
        "tool": "get_salesperson_performance",
        "date_range": {"start": since.isoformat(), "end": now.isoformat(), "days": days},
        "data": {"salespeople": perf},
        "chart_data": [
            {"label": p["salesperson_name"], "value": p["conversion_rate_percent"]} for p in perf
        ],
        "answer": top_msg,
        "limitations": "Includes only leads with an assigned salesperson.",
    }


def get_inventory_aging(*, dealership_id: uuid.UUID, min_days: int = 60) -> dict[str, Any]:
    """Return available vehicles that have remained unsold for more than min_days."""
    now = timezone.now()
    cutoff = now - timedelta(days=min_days)
    vehicles = list(
        InventoryVehicle.objects.filter(
            dealership_id=dealership_id,
            status=VehicleStatus.AVAILABLE,
            created_at__lte=cutoff,
        ).order_by("created_at")[:50]
    )
    items = [
        {
            "id": str(v.id),
            "vin": v.vin,
            "make": v.make,
            "model": v.model,
            "year": v.year,
            "listed_price": str(v.listed_price),
            "age_days": (now - v.created_at).days,
        }
        for v in vehicles
    ]
    return {
        "tool": "get_inventory_aging",
        "date_range": {"cutoff": cutoff.isoformat(), "min_days": min_days},
        "data": {"aged_count": len(items), "vehicles": items},
        "chart_data": [
            {"label": f"{i['make']} {i['model']}", "value": i["age_days"]} for i in items[:10]
        ],
        "answer": f"Found {len(items)} available vehicles unsold for more than {min_days} days.",
        "limitations": "Aging is measured from vehicle record created_at timestamp (capped at 50 rows).",
    }


def get_monthly_sales(*, dealership_id: uuid.UUID) -> dict[str, Any]:
    """Compare this month's won leads against last month."""
    now = timezone.now()
    this_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month_end = this_month_start - timedelta(microseconds=1)
    last_month_start = last_month_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    this_month_won = Lead.objects.filter(
        dealership_id=dealership_id,
        status=LeadStatus.WON,
        updated_at__gte=this_month_start,
    ).count()
    last_month_won = Lead.objects.filter(
        dealership_id=dealership_id,
        status=LeadStatus.WON,
        updated_at__gte=last_month_start,
        updated_at__lte=last_month_end,
    ).count()
    delta = this_month_won - last_month_won

    return {
        "tool": "get_monthly_sales",
        "date_range": {
            "last_month_start": last_month_start.isoformat(),
            "this_month_start": this_month_start.isoformat(),
            "as_of": now.isoformat(),
        },
        "data": {
            "this_month_won": this_month_won,
            "last_month_won": last_month_won,
            "delta": delta,
        },
        "chart_data": [
            {"label": "Last Month", "value": last_month_won},
            {"label": "This Month", "value": this_month_won},
        ],
        "answer": (
            f"This month has {this_month_won} won sales compared to {last_month_won} last month "
            f"(change: {delta:+d})."
        ),
        "limitations": "Based on Lead records marked 'won' in PostgreSQL.",
    }


def get_uncontacted_hot_leads(*, dealership_id: uuid.UUID) -> dict[str, Any]:
    """Return hot leads (>= 0.700 score or HOT_BUYING) with no salesperson reply yet."""
    hot_leads = (
        Lead.objects.select_related("customer", "conversation")
        .filter(dealership_id=dealership_id)
        .filter(Q(buying_intent_score__gte=Decimal("0.700")) | Q(intent_label="HOT_BUYING"))
        .exclude(status__in=(LeadStatus.WON, LeadStatus.LOST))
        .order_by("-buying_intent_score")[:50]
    )

    uncontacted = []
    for lead in hot_leads:
        has_salesperson_msg = False
        if lead.conversation_id:
            has_salesperson_msg = lead.conversation.messages.filter(
                sender_type=MessageSenderType.SALESPERSON
            ).exists()
        if not has_salesperson_msg:
            uncontacted.append(
                {
                    "lead_id": str(lead.id),
                    "customer_name": lead.customer.full_name,
                    "intent_label": lead.intent_label,
                    "buying_intent_score": str(lead.buying_intent_score),
                    "status": lead.status,
                }
            )

    return {
        "tool": "get_uncontacted_hot_leads",
        "date_range": {"as_of": timezone.now().isoformat()},
        "data": {"uncontacted_count": len(uncontacted), "leads": uncontacted},
        "chart_data": [],
        "answer": f"There are {len(uncontacted)} hot leads with no salesperson message yet.",
        "limitations": "Checks for absence of SALESPERSON messages in the linked conversation (capped at 50).",
    }


COPILOT_TOOLS = {
    "get_lead_count": get_lead_count,
    "get_conversion_rate": get_conversion_rate,
    "get_salesperson_performance": get_salesperson_performance,
    "get_inventory_aging": get_inventory_aging,
    "get_monthly_sales": get_monthly_sales,
    "get_uncontacted_hot_leads": get_uncontacted_hot_leads,
}
