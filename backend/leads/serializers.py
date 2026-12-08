"""Serializers for Lead and LeadEvent APIs."""

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from leads.models import Lead, LeadEvent


class LeadSerializer(serializers.ModelSerializer):
    """Serializer for structured dealership leads."""

    customer_id = serializers.UUIDField(write_only=True)
    conversation_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    assigned_to_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    dealership_id = serializers.UUIDField(required=False, write_only=True)
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)

    class Meta:
        model = Lead
        fields = (
            "id",
            "dealership",
            "dealership_id",
            "customer",
            "customer_id",
            "customer_name",
            "conversation",
            "conversation_id",
            "assigned_to",
            "assigned_to_id",
            "status",
            "intent_label",
            "buying_intent_score",
            "budget_min",
            "budget_max",
            "preferred_body_type",
            "preferred_fuel_type",
            "preferred_transmission",
            "preferred_models",
            "timeline",
            "requirements_metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "dealership",
            "customer",
            "conversation",
            "assigned_to",
            "created_at",
            "updated_at",
        )

    def validate_buying_intent_score(self, value: Decimal) -> Decimal:
        if value < Decimal("0") or value > Decimal("1"):
            raise serializers.ValidationError("buying_intent_score must be between 0 and 1.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        budget_min = attrs.get("budget_min", getattr(self.instance, "budget_min", None))
        budget_max = attrs.get("budget_max", getattr(self.instance, "budget_max", None))
        if budget_min is not None and budget_max is not None and budget_min > budget_max:
            raise serializers.ValidationError({"budget_max": "budget_max must be >= budget_min."})
        return attrs


class LeadEventSerializer(serializers.ModelSerializer):
    """Read-only serializer for LeadEvent audit entries."""

    class Meta:
        model = LeadEvent
        fields = ("id", "lead", "actor_user", "event_type", "payload", "created_at")
        read_only_fields = fields
