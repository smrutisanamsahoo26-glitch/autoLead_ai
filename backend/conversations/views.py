"""Conversation and Message REST API views."""

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from accounts.permissions import (
    IsSalesAgentOrAbove,
    IsSameDealershipObjectPermission,
    scope_queryset_to_user_dealership,
)
from config.tenancy import resolve_dealership_for_write
from conversations.models import Conversation, Message
from conversations.serializers import ConversationSerializer, MessageSerializer
from conversations.services import create_conversation, ingest_message


class ConversationViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Tenant-scoped conversation threads and nested message endpoints."""

    serializer_class = ConversationSerializer
    permission_classes = [IsSalesAgentOrAbove, IsSameDealershipObjectPermission]
    filterset_fields = ["mode", "channel", "detected_language", "assigned_to"]
    search_fields = ["customer__full_name", "customer__phone"]
    ordering_fields = ["last_message_at", "created_at"]
    ordering = ["-last_message_at", "-created_at"]

    def get_queryset(self) -> QuerySet[Conversation]:
        return scope_queryset_to_user_dealership(
            Conversation.objects.select_related("dealership", "customer", "assigned_to"),
            self.request.user,  # type: ignore[arg-type]
        )

    def perform_create(self, serializer: ConversationSerializer) -> None:
        data = dict(serializer.validated_data)
        dealership = resolve_dealership_for_write(
            self.request.user,  # type: ignore[arg-type]
            data.pop("dealership_id", None),
        )
        serializer.instance = create_conversation(
            dealership=dealership,
            customer_id=data["customer_id"],
            assigned_to_id=data.get("assigned_to_id"),
            channel=data.get("channel", "web"),
            detected_language=data.get("detected_language", "en"),
            metadata=data.get("metadata"),
        )

    @extend_schema(responses={200: MessageSerializer(many=True)})
    @action(detail=True, methods=["get", "post"], url_path="messages")
    def messages(self, request: Request, pk: str | None = None) -> Response:
        """List or idempotently append messages in a conversation."""
        conversation = self.get_object()

        if request.method == "GET":
            qs = Message.objects.filter(
                dealership_id=conversation.dealership_id,
                conversation=conversation,
            ).order_by("created_at")
            page = self.paginate_queryset(qs)
            if page is not None:
                return self.get_paginated_response(MessageSerializer(page, many=True).data)
            return Response(MessageSerializer(qs, many=True).data)

        serializer = MessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        msg, created = ingest_message(
            conversation=conversation,
            sender_type=serializer.validated_data["sender_type"],
            sender_user=request.user,  # type: ignore[arg-type]
            idempotency_key=serializer.validated_data["idempotency_key"],
            content=serializer.validated_data["content"],
            metadata=serializer.validated_data.get("metadata"),
        )
        out = MessageSerializer(msg).data
        return Response(out, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
