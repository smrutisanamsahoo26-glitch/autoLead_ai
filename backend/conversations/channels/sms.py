"""SMS gateway adapter interface (requires real credentials for live delivery)."""

import os
from typing import Any

from conversations.channels.base import (
    BaseChannel,
    ChannelDeliveryResult,
    ChannelNotConfiguredError,
    InboundWebhookMessage,
)


class SMSChannel(BaseChannel):
    """Adapter interface for future SMS gateway integration (e.g., Twilio/MSG91)."""

    channel_name = "sms"

    def __init__(self, *, api_key: str | None = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("SMS_PROVIDER_API_KEY", "")

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def send_message(
        self,
        *,
        recipient: str,
        content: str,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChannelDeliveryResult:
        if not self.is_configured():
            raise ChannelNotConfiguredError("SMSChannel requires SMS_PROVIDER_API_KEY.")
        raise NotImplementedError("Live SMS HTTP delivery is not enabled in MVP.")

    def parse_webhook(self, payload: dict[str, Any]) -> InboundWebhookMessage:
        return InboundWebhookMessage(
            channel=self.channel_name,
            provider_message_id=str(payload["provider_message_id"]),
            sender_phone=str(payload["customer_phone"]),
            content=str(payload["content"]),
            sender_name=str(payload.get("customer_name", "")),
            raw_payload=payload,
        )
