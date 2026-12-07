"""Privacy Gateway: hide private details in text before it reaches an LLM, and put them back after.

    from privacy_gateway import Gateway
    gw = Gateway()            # or Gateway("rules") for the model-free detector
    masked = gw.redact("...")

See privacy_gateway/gateway.py for the full surface. Importing this package loads no model.
"""

from __future__ import annotations

from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Span
from privacy_gateway.engine.model import ModelUnavailable
from privacy_gateway.engine.pack_format import ModelPackError
from privacy_gateway.gateway import (
    ChatReply,
    Conversation,
    EgressBlocked,
    Gateway,
    Held,
    Redacted,
    Restored,
    UnknownRequest,
)
from privacy_gateway.llm_client import LlmError, OpenAICompatible

__version__ = "0.1.0"

__all__ = [
    "ChatReply",
    "Conversation",
    "EgressBlocked",
    "EntityType",
    "Gateway",
    "Held",
    "Lang",
    "LlmError",
    "ModelPackError",
    "ModelUnavailable",
    "OpenAICompatible",
    "Redacted",
    "Restored",
    "Span",
    "UnknownRequest",
    "__version__",
]
