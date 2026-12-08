"""Conversation URL routes."""

from rest_framework.routers import DefaultRouter

from conversations.views import ConversationViewSet

router = DefaultRouter()
router.register("", ConversationViewSet, basename="conversation")

urlpatterns = router.urls
