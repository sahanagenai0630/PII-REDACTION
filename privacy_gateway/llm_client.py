"""The answering LLM: any endpoint that speaks the OpenAI chat-completions format.

The gateway does not ship or choose a model. `OpenAICompatible` points at whatever the host system
uses (a cloud API, a local Ollama or vLLM server, a LiteLLM proxy). `Gateway.chat` only ever passes
it text in which the private details are already placeholders. Any callable that takes the message
list and returns the reply text works in its place, so another SDK needs no adapter here.

`AsyncOpenAICompatible` is the same client for asyncio code; use it with `AsyncGateway.chat`.

Errors from both clients are `LlmError` and say what went wrong in general terms only (unreachable,
an HTTP status, a reply in the wrong shape). They never carry the prompt, the reply or the key.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Any

import httpx

from privacy_gateway.errors import PrivacyGatewayError

Message = dict[str, Any]
LLM = Callable[[list[Message]], str]
AsyncLLM = Callable[[list[Message]], Awaitable[str]]

__all__ = ["LLM", "AsyncLLM", "AsyncOpenAICompatible", "LlmError", "Message", "OpenAICompatible"]


class LlmError(RuntimeError, PrivacyGatewayError):
    """The answering LLM did not return a usable reply. Never contains the prompt or the reply."""


def _resolve_key(api_key: str | None, api_key_env: str | None) -> str | None:
    """The key to send. Naming a variable that is not set is an error now, not a silent 401 later."""
    if api_key:
        return api_key
    if api_key_env is None:
        return None
    value = os.environ.get(api_key_env, "").strip()
    if not value:
        raise ValueError(
            f"api_key_env names the environment variable {api_key_env}, but it is not set: "
            "set it, or leave api_key_env out for an endpoint that needs no key"
        )
    return value


def _reply_text(r: httpx.Response) -> str:
    """The reply text from a chat-completions response, or an LlmError that quotes none of it."""
    if r.status_code != 200:
        raise LlmError(f"the LLM endpoint answered HTTP {r.status_code}")
    try:
        content = r.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LlmError("the LLM endpoint's reply was not in the chat-completions format") from None
    if not isinstance(content, str):
        raise LlmError("the LLM endpoint's reply had no text")
    return content


class _Settings:
    """What the sync and async clients share: the URL, the model, the key and the request body."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None,
        api_key_env: str | None,
        headers: dict[str, str] | None,
        params: dict[str, Any] | None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._key = _resolve_key(api_key, api_key_env)
        self._headers = dict(headers or {})
        self._params = dict(params or {})

    def _request_headers(self) -> dict[str, str]:
        headers = dict(self._headers)
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    def _body(self, messages: list[Message]) -> dict[str, Any]:
        return {**self._params, "model": self.model, "messages": messages, "stream": False}

    def __repr__(self) -> str:  # never the key or the headers
        return f"{type(self).__name__}(url={self.url!r}, model={self.model!r})"


class OpenAICompatible(_Settings):
    """A blocking client for one chat-completions endpoint. Call it with the messages; it returns the text.

        llm = OpenAICompatible("https://llm.example/v1", "any-model", api_key_env="LLM_API_KEY")
        gw.chat(messages, llm)

    Args:
        base_url: The API root, up to and including the version, for example `https://llm.example/v1`.
            `/chat/completions` is added to it.
        model: The model name sent in every request.
        api_key: The key, sent as `Authorization: Bearer ...`. Prefer `api_key_env`, so the key is
            not in your code.
        api_key_env: The name of the environment variable holding the key. Read once, here. If the
            variable is not set, a ValueError naming it is raised.
        timeout: Seconds to wait for the endpoint. Not used when you pass `client`.
        headers: Extra headers for every request (for example an organisation or routing header).
        params: Extra body fields for every request, such as `{"temperature": 0}`.
        client: Your own `httpx.Client` (to set proxies, certificates or limits). You keep
            ownership: `close()` leaves it open.

    Use it as a context manager, or call `close()`, to release the connection pool. Requests are not
    streamed: the whole reply is needed before placeholders can be restored (for streamed replies see
    `privacy_gateway.streaming.StreamRestorer`).
    """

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
        super().__init__(base_url, model, api_key, api_key_env, headers, params)
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def __call__(self, messages: list[Message]) -> str:
        """Send the messages and return the reply text. Raises LlmError on any failure."""
        try:
            r = self._client.post(self.url, json=self._body(messages), headers=self._request_headers())
        except httpx.HTTPError as e:
            raise LlmError(f"the LLM endpoint could not be reached ({type(e).__name__})") from None
        return _reply_text(r)

    def close(self) -> None:
        """Close the HTTP client this object created. A client you passed in is left open."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> OpenAICompatible:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


class AsyncOpenAICompatible(_Settings):
    """The asyncio version of `OpenAICompatible`: `await llm(messages)` returns the reply text.

        async with AsyncOpenAICompatible("https://llm.example/v1", "any-model", api_key_env="LLM_API_KEY") as llm:
            reply = await AsyncGateway(gw).chat(messages, llm)

    The arguments are those of `OpenAICompatible`, except that `client` is an `httpx.AsyncClient`.
    The errors are the same too: `LlmError` without any prompt or reply text, and a ValueError at
    construction when `api_key_env` names a variable that is not set. Call `aclose()` or use
    `async with` to release the connection pool; a client you passed in is left open.
    """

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
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(base_url, model, api_key, api_key_env, headers, params)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def __call__(self, messages: list[Message]) -> str:
        """Send the messages and return the reply text. Raises LlmError on any failure."""
        try:
            r = await self._client.post(self.url, json=self._body(messages), headers=self._request_headers())
        except httpx.HTTPError as e:
            raise LlmError(f"the LLM endpoint could not be reached ({type(e).__name__})") from None
        return _reply_text(r)

    async def aclose(self) -> None:
        """Close the HTTP client this object created. A client you passed in is left open."""
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> AsyncOpenAICompatible:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.aclose()
