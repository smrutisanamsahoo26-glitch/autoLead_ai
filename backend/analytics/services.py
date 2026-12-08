"""Tenant-scoped business intelligence and dashboard analytics services."""

from decimal import Decimal
from typing import Any
import uuid

from django.db.models import Avg, Count, Q

from agents.models import HumanReview, HumanReviewStatus
from conversations.models import Conversation, ConversationMode
from customers.models import Customer
from inventory.models import InventoryVehicle, VehicleStatus
from leads.models import Lead, LeadStatus


def get_dashboard_summary(dealership_id: uuid.UUID) -> dict[str, Any]:
    """Return high-level dealership KPIs scoped strictly to dealership_id."""
    conv_agg = Conversation.objects.filter(dealership_id=dealership_id).aggregate(
        total=Count("id"),
        ai_active=Count("id", filter=Q(mode=ConversationMode.AI_ACTIVE)),
        pending_approval=Count("id", filter=Q(mode=ConversationMode.PENDING_APPROVAL)),
        human_handover=Count("id", filter=Q(mode=ConversationMode.HUMAN_HANDOVER)),
    )
    lead_agg = Lead.objects.filter(dealership_id=dealership_id).aggregate(
        total=Count("id"),
        high_intent=Count("id", filter=Q(buying_intent_score__gte=Decimal("0.700"))),
    )
    return {
        "dealership_id": str(dealership_id),
        "total_customers": Customer.objects.filter(dealership_id=dealership_id).count(),
        "available_inventory": InventoryVehicle.objects.filter(
            dealership_id=dealership_id, status=VehicleStatus.AVAILABLE
        ).count(),
        "conversations": conv_agg,
        "leads": lead_agg,
        "pending_human_reviews": HumanReview.objects.filter(
            dealership_id=dealership_id, status=HumanReviewStatus.PENDING
        ).count(),
    }


def get_dashboard_leads(dealership_id: uuid.UUID) -> dict[str, Any]:
    """Return lead distribution by status and intent_label for dealership_id."""
    by_status = list(
        Lead.objects.filter(dealership_id=dealership_id)
        .values("status")
        .annotate(count=Count("id"))
        .order_by("status")
    )
    by_intent = list(
        Lead.objects.filter(dealership_id=dealership_id)
        .values("intent_label")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    return {
        "dealership_id": str(dealership_id),
        "by_status": by_status,
        "by_intent_label": by_intent,
    }


def get_dashboard_conversions(dealership_id: uuid.UUID) -> dict[str, Any]:
    """Return lead conversion metrics scoped to dealership_id."""
    agg = Lead.objects.filter(dealership_id=dealership_id).aggregate(
        total=Count("id"),
        won=Count("id", filter=Q(status=LeadStatus.WON)),
        lost=Count("id", filter=Q(status=LeadStatus.LOST)),
        qualified=Count("id", filter=Q(status=LeadStatus.QUALIFIED)),
        avg_intent=Avg("buying_intent_score"),
    )
    total = agg["total"] or 0
    won = agg["won"] or 0
    conversion_rate = round((won / total) * 100, 2) if total > 0 else 0.0
    avg_score = round(float(agg["avg_intent"] or 0), 3)
    return {
        "dealership_id": str(dealership_id),
        "total_leads": total,
        "won_leads": won,
        "lost_leads": agg["lost"] or 0,
        "qualified_leads": agg["qualified"] or 0,
        "conversion_rate_percent": conversion_rate,
        "avg_buying_intent_score": avg_score,
    }
