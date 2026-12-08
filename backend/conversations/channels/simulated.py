"""Working simulated messaging channel for MVP and deterministic testing."""

from typing import Any
import uuid

from conversations.channels.base import (
    BaseChannel,
    ChannelDeliveryResult,
    InboundWebhookMessage,
)


class SimulatedChannel(BaseChannel):
    """In-platform simulated messaging channel (MVP)."""

    channel_name = "simulated"

    def is_configured(self) -> bool:
        return True

    def send_message(
        self,
        *,
        recipient: str,
        content: str,
        idempotency_key: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChannelDeliveryResult:
        meta = metadata or {}
        if meta.get("simulate_failure"):
            return ChannelDeliveryResult(
                success=False,
                provider_message_id="",
                status="FAILED",
                error_message="Simulated channel delivery failure.",
                raw_response={"simulated": True, "idempotency_key": idempotency_key},
            )

        provider_id = f"sim_{uuid.uuid5(uuid.NAMESPACE_DNS, idempotency_key)}"
        return ChannelDeliveryResult(
            success=True,
            provider_message_id=provider_id,
            status="SENT",
            raw_response={"simulated": True, "recipient": recipient},
        )

    def parse_webhook(self, payload: dict[str, Any]) -> InboundWebhookMessage:
        return InboundWebhookMessage(
            channel=str(payload.get("channel") or self.channel_name),
            provider_message_id=str(payload["provider_message_id"]),
            sender_phone=str(payload["customer_phone"]),
            content=str(payload["content"]),
            sender_name=str(payload.get("customer_name", "")),
            raw_payload=payload,
        )
