"""WhatsApp Cloud API adapter interface (requires real credentials for live delivery)."""

import os
from typing import Any

from conversations.channels.base import (
    BaseChannel,
    ChannelDeliveryResult,
    ChannelNotConfiguredError,
    InboundWebhookMessage,
)


class WhatsAppChannel(BaseChannel):
    """Adapter interface for future Meta WhatsApp Business Cloud API integration."""

    channel_name = "whatsapp"

    def __init__(
        self,
        *,
        api_token: str | None = None,
        phone_number_id: str | None = None,
    ) -> None:
        self._api_token = api_token if api_token is not None else os.environ.get("WHATSAPP_API_TOKEN", "")
        self._phone_number_id = (
            phone_number_id
            if phone_number_id is not None
            else os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
        )

    def is_configured(self) -> bool:
        return bool(self._api_token and self._phone_number_id)

    def send_message(
        self,
        *,
        recipient: str,
        content: str,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChannelDeliveryResult:
        if not self.is_configured():
            raise ChannelNotConfiguredError(
                "WhatsAppChannel requires WHATSAPP_API_TOKEN and WHATSAPP_PHONE_NUMBER_ID."
            )
        raise NotImplementedError("Live WhatsApp HTTP delivery is not enabled in MVP.")

    def parse_webhook(self, payload: dict[str, Any]) -> InboundWebhookMessage:
        return InboundWebhookMessage(
            channel=self.channel_name,
            provider_message_id=str(payload["provider_message_id"]),
            sender_phone=str(payload["customer_phone"]),
            content=str(payload["content"]),
            sender_name=str(payload.get("customer_name", "")),
            raw_payload=payload,
        )
