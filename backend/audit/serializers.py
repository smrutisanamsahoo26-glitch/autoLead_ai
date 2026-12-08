"""Serializers for security events, policies, and audit logs."""

from rest_framework import serializers

from audit.models import AuditLog, SecurityEvent, SecurityPolicy


class SecurityEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = SecurityEvent
        fields = (
            "id",
            "dealership",
            "conversation",
            "agent_run",
            "event_type",
            "severity",
            "risk_score",
            "blocked",
            "redacted_excerpt",
            "matched_rules",
            "trace_id",
            "metadata",
            "created_at",
        )
        read_only_fields = fields


class SecurityPolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = SecurityPolicy
        fields = (
            "id",
            "dealership",
            "name",
            "max_input_length",
            "max_model_calls_per_run",
            "block_on_injection",
            "mask_pii_in_logs",
            "require_human_approval_for_discounts",
            "require_grounding_validation",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = (
            "id",
            "dealership",
            "actor_user",
            "action",
            "resource_type",
            "resource_id",
            "trace_id",
            "metadata",
            "created_at",
        )
        read_only_fields = fields
