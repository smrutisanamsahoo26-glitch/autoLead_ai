"""Messaging channel abstractions and adapters."""

from conversations.channels.base import (
    BaseChannel,
    ChannelDeliveryResult,
    ChannelNotConfiguredError,
    InboundWebhookMessage,
)
from conversations.channels.simulated import SimulatedChannel
from conversations.channels.sms import SMSChannel
from conversations.channels.whatsapp import WhatsAppChannel

__all__ = [
    "BaseChannel",
    "ChannelDeliveryResult",
    "ChannelNotConfiguredError",
    "InboundWebhookMessage",
    "SMSChannel",
    "SimulatedChannel",
    "WhatsAppChannel",
]
