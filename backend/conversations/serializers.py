"""Serializers for Conversation and Message APIs."""

from rest_framework import serializers

from conversations.models import Conversation, Message


class ConversationSerializer(serializers.ModelSerializer):
    """Serializer for conversation threads."""

    customer_id = serializers.UUIDField(write_only=True)
    assigned_to_id = serializers.UUIDField(required=False, allow_null=True, write_only=True)
    dealership_id = serializers.UUIDField(required=False, write_only=True)
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)

    class Meta:
        model = Conversation
        fields = (
            "id",
            "dealership",
            "dealership_id",
            "customer",
            "customer_id",
            "customer_name",
            "assigned_to",
            "assigned_to_id",
            "channel",
            "mode",
            "detected_language",
            "last_message_at",
            "metadata",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "dealership",
            "customer",
            "assigned_to",
            "mode",
            "last_message_at",
            "created_at",
            "updated_at",
        )


class MessageSerializer(serializers.ModelSerializer):
    """Serializer for conversation messages."""

    class Meta:
        model = Message
        fields = (
            "id",
            "dealership",
            "conversation",
            "sender_type",
            "sender_user",
            "idempotency_key",
            "content",
            "status",
            "ai_processed_at",
            "metadata",
            "created_at",
        )
        read_only_fields = (
            "id",
            "dealership",
            "conversation",
            "sender_user",
            "status",
            "ai_processed_at",
            "created_at",
        )
