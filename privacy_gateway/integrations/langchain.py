"""LangChain: put the gateway around a chat model, so the model only ever receives placeholders.

    from privacy_gateway import Gateway
    from privacy_gateway.integrations.langchain import protect

    safe_model = protect(chat_model, Gateway())
    text = safe_model.invoke([("user", "Call Eleanor Whitfield on 07700 900123.")])

`protect` returns a Runnable. Its input is what a chat model takes (text, a list of messages, or a
prompt value). Its output is the reply as text, with the real values put back. Inside, it is one
`Gateway.chat` call: the messages are masked, checked, sent to the wrapped model, and the reply is
restored. `Held` and `EgressBlocked` are raised as they are from `Gateway.chat`, and nothing is sent
to the model then.

Needs `langchain-core`, which is not installed with privacy-gateway. It is imported when this
module is imported, not before.

What it does not cover, so that nothing unchecked is sent:

- Tool calls, tool results and function messages are refused with a TypeError. Their arguments are
  structured data this adapter cannot mask. Mask them yourself with `Gateway.conversation()`.
- Only the role and the content of each message are sent on. A message's `name` and extra fields are
  dropped, because they are not masked.
- The reply is returned whole, as text. Token streaming and the model's other output (tool calls,
  usage data) are not passed through. For streamed replies see `privacy_gateway.streaming`.

Tracing: the Runnable's own input is the original, unmasked text, and its output is the restored
reply. LangChain callbacks and tracers attached to a chain see both. Do not send traces of a chain
that contains this Runnable to a service outside your network. The wrapped model's own run, nested
inside, only shows masked text.
"""

from __future__ import annotations

import importlib
from typing import Any

from privacy_gateway.aio import AsyncGateway
from privacy_gateway.gateway import Gateway
from privacy_gateway.llm_client import Message

__all__ = ["protect"]

try:
    # Loaded by name so the package type-checks and imports without langchain-core installed.
    _messages: Any = importlib.import_module("langchain_core.messages")
    _prompt_values: Any = importlib.import_module("langchain_core.prompt_values")
    _runnables: Any = importlib.import_module("langchain_core.runnables")
except ImportError as e:  # pragma: no cover - exercised only without the optional dependency
    raise ImportError(
        "privacy_gateway.integrations.langchain needs the langchain-core package: pip install langchain-core"
    ) from e

# LangChain message type -> chat-completions role. Anything else is refused.
_ROLES = {"human": "user", "ai": "assistant", "system": "system"}


def _content(content: Any) -> Any:
    """Message content as `Gateway.chat` takes it: text, or a list of parts (which it checks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return [{"type": "text", "text": part} if isinstance(part, str) else part for part in content]
    raise TypeError("message content must be text or a list of parts")


def _to_dicts(value: Any) -> list[Message]:
    """The Runnable's input as role/content dicts. Refuses what cannot be masked."""
    if isinstance(value, str):
        return [{"role": "user", "content": value}]
    if isinstance(value, _prompt_values.PromptValue):
        value = value.to_messages()
    if not isinstance(value, (list, tuple)):
        raise TypeError("the input must be text, a list of messages or a prompt value")
    out: list[Message] = []
    for message in _messages.convert_to_messages(list(value)):
        kind = message.type
        if kind == "chat":
            role = str(message.role)
        elif kind in _ROLES:
            role = _ROLES[kind]
        else:
            raise TypeError(f"{kind} messages cannot be masked by this adapter and are refused")
        extra = getattr(message, "additional_kwargs", None) or {}
        if (
            getattr(message, "tool_calls", None)
            or getattr(message, "invalid_tool_calls", None)
            or extra.get("tool_calls")
            or extra.get("function_call")
        ):
            raise TypeError("messages with tool calls cannot be masked by this adapter and are refused")
        out.append({"role": role, "content": _content(message.content)})
    return out


def _to_langchain(masked: list[Message]) -> list[Any]:
    """Masked role/content dicts back to LangChain messages for the wrapped model."""
    out: list[Any] = []
    for message in masked:
        role, content = message["role"], message["content"]
        if role == "user":
            out.append(_messages.HumanMessage(content=content))
        elif role == "assistant":
            out.append(_messages.AIMessage(content=content))
        elif role == "system":
            out.append(_messages.SystemMessage(content=content))
        else:
            out.append(_messages.ChatMessage(role=role, content=content))
    return out


def _reply_text(reply: Any) -> str:
    """The text of what the wrapped model returned (a message or plain text)."""
    content = reply if isinstance(reply, str) else getattr(reply, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    raise TypeError("the wrapped runnable must return a message or text")


def protect(runnable: Any, gateway: Gateway, **chat_options: Any) -> Any:
    """Wrap a chat model (or any Runnable that takes messages) so it only receives masked messages.

    Args:
        runnable: The model to protect: a LangChain chat model, or a Runnable that takes a list of
            messages and returns a message or text.
        gateway: The `Gateway` that masks and restores.
        **chat_options: Passed to every `Gateway.chat` call, for example `lang="en"`,
            `allow_held=False` or `system_messages="full"`.

    Returns:
        A Runnable. `invoke` and `ainvoke` return the restored reply text. `ainvoke` masks in a
        worker thread and awaits the model's `ainvoke`.
    """
    if not (hasattr(runnable, "invoke") and hasattr(runnable, "ainvoke")):
        raise TypeError("protect() needs a LangChain Runnable (something with invoke and ainvoke)")
    if not isinstance(gateway, Gateway):
        raise TypeError("protect() needs a privacy_gateway.Gateway")
    agateway = AsyncGateway(gateway)

    def _invoke(value: Any, config: Any) -> str:
        def model(masked: list[Message]) -> str:
            return _reply_text(runnable.invoke(_to_langchain(masked), config))

        return gateway.chat(_to_dicts(value), model, **chat_options).text

    async def _ainvoke(value: Any, config: Any) -> str:
        async def model(masked: list[Message]) -> str:
            return _reply_text(await runnable.ainvoke(_to_langchain(masked), config))

        return (await agateway.chat(_to_dicts(value), model, **chat_options)).text

    return _runnables.RunnableLambda(_invoke, afunc=_ainvoke, name="PrivacyGateway")
