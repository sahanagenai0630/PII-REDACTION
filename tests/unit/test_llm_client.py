"""The answering-LLM clients: key handling, closing, the async client, and errors that carry no content."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from privacy_gateway.llm_client import AsyncOpenAICompatible, LlmError, OpenAICompatible

URL = "https://llm.test/v1"
MESSAGES = [{"role": "user", "content": "Dear [NAME_1], your card [CARD_1] is blocked."}]
SECRET_REPLY = "the reply body that must never be quoted"


def _ok(text: str = "Dear [NAME_1], noted.") -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}}]})


# ---------------------------------------------------------------- the key
def test_an_unset_api_key_env_is_an_error_that_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXAMPLE_LLM_KEY", raising=False)
    for cls in (OpenAICompatible, AsyncOpenAICompatible):
        with pytest.raises(ValueError, match="EXAMPLE_LLM_KEY"):
            cls(URL, "m", api_key_env="EXAMPLE_LLM_KEY")
    monkeypatch.setenv("EXAMPLE_LLM_KEY", "   ")  # blank counts as unset
    with pytest.raises(ValueError, match="EXAMPLE_LLM_KEY"):
        OpenAICompatible(URL, "m", api_key_env="EXAMPLE_LLM_KEY")


def test_the_key_is_read_from_the_named_variable_and_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAMPLE_LLM_KEY", "made-up-key-123")
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization", "")
        return _ok()

    llm = OpenAICompatible(
        URL, "m", api_key_env="EXAMPLE_LLM_KEY", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert llm(MESSAGES) == "Dear [NAME_1], noted."
    assert seen["auth"] == "Bearer made-up-key-123"
    assert "made-up-key-123" not in repr(llm)


def test_an_explicit_key_wins_and_no_key_sends_no_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXAMPLE_LLM_KEY", raising=False)
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        return _ok()

    client = httpx.Client(transport=httpx.MockTransport(handler))
    OpenAICompatible(URL, "m", api_key="made-up-direct", api_key_env="EXAMPLE_LLM_KEY", client=client)(MESSAGES)
    OpenAICompatible(URL, "m", client=client)(MESSAGES)
    assert seen == ["Bearer made-up-direct", None]


# ---------------------------------------------------------------- closing
def test_close_and_the_context_manager_close_the_client() -> None:
    llm = OpenAICompatible(URL, "m")
    assert not llm._client.is_closed
    llm.close()
    assert llm._client.is_closed

    with OpenAICompatible(URL, "m") as managed:
        inner = managed._client
        assert not inner.is_closed
    assert inner.is_closed


def test_a_client_passed_in_is_left_open() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: _ok()))
    with OpenAICompatible(URL, "m", client=client) as llm:
        assert llm(MESSAGES)
    assert not client.is_closed
    client.close()


# ---------------------------------------------------------------- the async client
def _async_client(handler: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def test_the_async_client_returns_the_reply_text() -> None:
    sent: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["url"] = str(request.url)
        sent["body"] = json.loads(request.content)
        sent["auth"] = request.headers.get("authorization")
        sent["extra"] = request.headers.get("x-team")
        return _ok("Dear [NAME_1], your card is blocked.")

    async def run() -> str:
        llm = AsyncOpenAICompatible(
            URL + "/",
            "m1",
            api_key="made-up-key",
            headers={"X-Team": "care"},
            params={"temperature": 0, "stream": True},
            client=_async_client(handler),
        )
        return await llm(MESSAGES)

    assert asyncio.run(run()) == "Dear [NAME_1], your card is blocked."
    assert sent["url"] == "https://llm.test/v1/chat/completions"
    assert sent["body"] == {"temperature": 0, "model": "m1", "messages": MESSAGES, "stream": False}
    assert sent["auth"] == "Bearer made-up-key" and sent["extra"] == "care"


def test_async_errors_carry_no_content() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(SECRET_REPLY, request=request)

    handlers = {
        "HTTP 500": lambda r: httpx.Response(500, text=SECRET_REPLY),
        "chat-completions format": lambda r: httpx.Response(200, json={"detail": SECRET_REPLY}),
        "format": lambda r: httpx.Response(200, text=SECRET_REPLY),
        "no text": lambda r: httpx.Response(200, json={"choices": [{"message": {"content": [SECRET_REPLY]}}]}),
        "could not be reached (ConnectError)": unreachable,
    }

    async def run(handler: object) -> str:
        llm = AsyncOpenAICompatible(URL, "m", client=_async_client(handler))
        with pytest.raises(LlmError) as e:
            await llm(MESSAGES)
        assert e.value.__cause__ is None  # no chained httpx error carrying the body
        return str(e.value)

    for expected, handler in handlers.items():
        message = asyncio.run(run(handler))
        assert expected in message
        assert SECRET_REPLY not in message and "NAME_1" not in message and "CARD_1" not in message


def test_sync_errors_carry_no_content() -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(SECRET_REPLY, request=request)

    for handler in (lambda r: httpx.Response(429, text=SECRET_REPLY), unreachable):
        llm = OpenAICompatible(URL, "m", client=httpx.Client(transport=httpx.MockTransport(handler)))
        with pytest.raises(LlmError) as e:
            llm(MESSAGES)
        assert SECRET_REPLY not in str(e.value) and "NAME_1" not in str(e.value)


def test_aclose_and_async_with_close_the_client() -> None:
    async def run() -> None:
        llm = AsyncOpenAICompatible(URL, "m")
        await llm.aclose()
        assert llm._client.is_closed
        async with AsyncOpenAICompatible(URL, "m") as managed:
            inner = managed._client
            assert not inner.is_closed
        assert inner.is_closed
        mine = _async_client(lambda r: _ok())
        async with AsyncOpenAICompatible(URL, "m", client=mine) as llm2:
            assert await llm2(MESSAGES)
        assert not mine.is_closed
        await mine.aclose()

    asyncio.run(run())
