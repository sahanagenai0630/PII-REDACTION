"""Privacy Gateway: hide private details in text before it reaches an LLM, and put them back after.

    from privacy_gateway import Gateway
    gw = Gateway()            # or Gateway("rules") for the model-free detector
    masked = gw.redact("...")

The full surface is described in docs/component/python-api.md. Importing this package loads no
model library, no web framework and no integration.
"""

from __future__ import annotations

import logging

from privacy_gateway.aio import AsyncGateway
from privacy_gateway.config import ConfigError, GatewayConfig
from privacy_gateway.contracts.api import HoldReason
from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Span
from privacy_gateway.engine.model import ModelPackConflict, ModelUnavailable
from privacy_gateway.engine.pack_format import ModelPackError
from privacy_gateway.engine.vault import VaultConfigError, VaultFull
from privacy_gateway.errors import PrivacyGatewayError
from privacy_gateway.gateway import (
    ChatReply,
    Conversation,
    EgressBlocked,
    Event,
    Gateway,
    Held,
    Redacted,
    RestoreIncomplete,
    Restored,
    UnknownRequest,
    VaultStore,
)
from privacy_gateway.llm_client import AsyncOpenAICompatible, LlmError, OpenAICompatible
from privacy_gateway.messages import UnsupportedMessage
from privacy_gateway.policy import Policy
from privacy_gateway.streaming import StreamRestorer

# A library does not configure logging. Without a handler of the host's own, events go nowhere
# (and Python prints no "no handlers" warning); attach a handler to "privacy_gateway" to see them.
logging.getLogger("privacy_gateway").addHandler(logging.NullHandler())

__version__ = "0.1.0"

__all__ = [
    "AsyncGateway",
    "AsyncOpenAICompatible",
    "ChatReply",
    "ConfigError",
    "Conversation",
    "EgressBlocked",
    "EntityType",
    "Event",
    "Gateway",
    "GatewayConfig",
    "Held",
    "HoldReason",
    "Lang",
    "LlmError",
    "ModelPackConflict",
    "ModelPackError",
    "ModelUnavailable",
    "OpenAICompatible",
    "Policy",
    "PrivacyGatewayError",
    "Redacted",
    "RestoreIncomplete",
    "Restored",
    "Span",
    "StreamRestorer",
    "UnknownRequest",
    "UnsupportedMessage",
    "VaultConfigError",
    "VaultFull",
    "VaultStore",
    "__version__",
]
