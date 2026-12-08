"""Conversation URL routes."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from conversations.views import ConversationViewSet, InboundWebhookView

router = DefaultRouter()
router.register("", ConversationViewSet, basename="conversation")

urlpatterns = [
    path("webhooks/inbound/", InboundWebhookView.as_view(), name="conversation-webhook-inbound"),
    *router.urls,
]
