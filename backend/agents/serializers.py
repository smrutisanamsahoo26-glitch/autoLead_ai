"""Serializers for AutoLead Agent execution and trace APIs."""

from rest_framework import serializers

from agents.models import AgentRun, HumanReview, ModelCall


class RunConversationAgentSerializer(serializers.Serializer):
    """Input serializer to trigger an asynchronous agent run on a conversation."""

    message_id = serializers.UUIDField(required=False)
    message = serializers.CharField(required=False, allow_blank=False)
    idempotency_key = serializers.CharField(required=False, max_length=128)

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("message_id") and not attrs.get("message"):
            raise serializers.ValidationError("Provide either message_id or message.")
        if attrs.get("message") and not attrs.get("idempotency_key"):
            raise serializers.ValidationError(
                {"idempotency_key": "idempotency_key is required when providing message."}
            )
        return attrs


class ResumeAgentRunSerializer(serializers.Serializer):
    """Input serializer for approving, editing, or rejecting an interrupted AgentRun."""

    action = serializers.ChoiceField(choices=("approve", "edit", "reject"))
    final_response = serializers.CharField(required=False, allow_blank=True, default="")


class ModelCallSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelCall
        fields = (
            "id",
            "task_type",
            "provider",
            "model_name",
            "prompt_tokens",
            "completion_tokens",
            "estimated_cost_usd",
            "latency_ms",
            "status",
            "created_at",
        )


class HumanReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = HumanReview
        fields = (
            "id",
            "reason",
            "drafted_response",
            "final_response",
            "status",
            "reviewer",
            "reviewed_at",
            "created_at",
        )


class AgentRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentRun
        fields = (
            "id",
            "dealership",
            "conversation",
            "trigger_message",
            "workflow_name",
            "trace_id",
            "status",
            "requires_human_review",
            "total_latency_ms",
            "output_state",
            "error_message",
            "created_at",
            "updated_at",
        )


class AgentRunTraceSerializer(AgentRunSerializer):
    model_calls = ModelCallSerializer(many=True, read_only=True)
    human_reviews = HumanReviewSerializer(many=True, read_only=True)
    node_trace = serializers.SerializerMethodField()

    class Meta(AgentRunSerializer.Meta):
        fields = AgentRunSerializer.Meta.fields + (
            "node_trace",
            "model_calls",
            "human_reviews",
        )

    def get_node_trace(self, obj: AgentRun) -> list[str]:
        return list((obj.output_state or {}).get("node_trace", []))
