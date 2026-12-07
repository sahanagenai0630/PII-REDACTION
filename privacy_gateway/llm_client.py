"""The answering LLM: any endpoint that speaks the OpenAI chat-completions format.

The gateway does not ship or choose a model. `OpenAICompatible` points at whatever the host system
uses (a cloud API, a local Ollama or vLLM server, a LiteLLM proxy). `Gateway.chat` only ever passes
it text in which the private details are already placeholders. Any callable that takes the message
list and returns the reply text works in its place, so another SDK needs no adapter here.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import httpx

Message = dict[str, Any]
LLM = Callable[[list[Message]], str]


class LlmError(RuntimeError):
    """The answering LLM did not return a usable reply. Never contains the prompt or the reply."""


class OpenAICompatible:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        api_key_env: str | None = None,
        timeout: float = 60.0,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._key = api_key or (os.environ.get(api_key_env) if api_key_env else None)
        self._headers = dict(headers or {})
        self._params = dict(params or {})
        self._client = client or httpx.Client(timeout=timeout)

    def __call__(self, messages: list[Message]) -> str:
        headers = dict(self._headers)
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        body = {**self._params, "model": self.model, "messages": messages, "stream": False}
        try:
            r = self._client.post(self.url, json=body, headers=headers)
        except httpx.HTTPError as e:
            raise LlmError(f"the LLM endpoint could not be reached ({type(e).__name__})") from None
        if r.status_code != 200:
            raise LlmError(f"the LLM endpoint answered HTTP {r.status_code}")
        try:
            content = r.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LlmError("the LLM endpoint's reply was not in the chat-completions format") from None
        if not isinstance(content, str):
            raise LlmError("the LLM endpoint's reply had no text")
        return content
