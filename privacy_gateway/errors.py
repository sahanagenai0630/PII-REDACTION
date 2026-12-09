"""The one base class of every error this package raises on purpose.

    from privacy_gateway import PrivacyGatewayError

    try:
        reply = gw.chat(messages, llm)
    except PrivacyGatewayError:
        ...                       # held, blocked, unsupported message, LLM failure, vault or pack problem

Each error keeps the built-in base it always had (`RuntimeError`, `KeyError`, `TypeError`), so
existing `except` clauses keep working. Wrong arguments still raise plain `TypeError` or `ValueError`.
This module imports nothing, so every other module of the package can use it.
"""

from __future__ import annotations


class PrivacyGatewayError(Exception):
    """Base of Held, EgressBlocked, UnknownRequest, RestoreIncomplete, UnsupportedMessage, LlmError,
    ModelUnavailable, ModelPackError, VaultConfigError, VaultFull and ConfigError."""
