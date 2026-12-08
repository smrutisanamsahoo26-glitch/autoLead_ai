"""Base messaging channel interface and normalized schemas."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ChannelNotConfiguredError(Exception):
    """Raised when an external messaging channel lacks required provider credentials."""


@dataclass(frozen=True)
class ChannelDeliveryResult:
    """Normalized result returned by channel adapters on outbound send."""

    success: bool
    provider_message_id: str = ""
    status: str = "SENT"
    error_message: str = ""
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InboundWebhookMessage:
    """Normalized inbound message parsed from a channel webhook payload."""

    channel: str
    provider_message_id: str
    sender_phone: str
    content: str
    sender_name: str = ""
    raw_payload: dict[str, Any] = field(default_factory=dict)


class BaseChannel(ABC):
    """Abstract channel adapter for inbound webhook parsing and outbound delivery."""

    channel_name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if the channel is ready to send/receive messages."""

    @abstractmethod
    def send_message(
        self,
        *,
        recipient: str,
        content: str,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChannelDeliveryResult:
        """Send an outbound message to a customer."""

    @abstractmethod
    def parse_webhook(self, payload: dict[str, Any]) -> InboundWebhookMessage:
        """Parse and validate a channel-specific inbound webhook payload."""
