"""AsyncGateway: the same gateway from asyncio code, with the CPU work off the event loop."""

from __future__ import annotations

import asyncio
import functools
import threading
import time

import httpx
import pytest

from privacy_gateway.aio import AsyncGateway
from privacy_gateway.gateway import EgressBlocked, Gateway
from privacy_gateway.llm_client import AsyncOpenAICompatible, Message

# Made-up values that the rules detector finds without a model.
EMAIL = "asha.verma@example.test"
PAN = "AKRPK4821M"
QUESTION = f"My email is {EMAIL} and my PAN is {PAN}. Please confirm both."


@pytest.fixture(scope="module")
def gw() -> Gateway:
    return Gateway("rules")


def _text_of(messages: list[Message]) -> str:
    return " ".join(str(m["content"]) for m in messages)


def test_chat_with_an_async_callable_sends_only_placeholders(gw: Gateway) -> None:
    seen: dict[str, object] = {}

    async def llm(messages: list[Message]) -> str:
        seen["messages"] = messages
        seen["thread"] = threading.get_ident()
        await asyncio.sleep(0)
        return "Confirmed: [EMAIL_1] and [PAN_1]."

    async def run() -> tuple[str, int]:
        reply = await AsyncGateway(gw).chat([{"role": "user", "content": QUESTION}], llm)
        return reply.text, threading.get_ident()

    text, loop_thread = asyncio.run(run())
    assert text == f"Confirmed: {EMAIL} and {PAN}."
    sent = _text_of(seen["messages"])  # type: ignore[arg-type]
    assert EMAIL not in sent and PAN not in sent
    assert "[EMAIL_1]" in sent and "[PAN_1]" in sent
    assert seen["thread"] == loop_thread  # the async LLM ran on the caller's event loop


def test_chat_with_a_sync_callable_runs_it_off_the_loop(gw: Gateway) -> None:
    seen: dict[str, object] = {}

    def llm(messages: list[Message]) -> str:
        seen["thread"] = threading.get_ident()
        seen["sent"] = _text_of(messages)
        return "Noted [EMAIL_1]."

    async def run() -> tuple[str, int]:
        reply = await AsyncGateway(gw).chat([{"role": "user", "content": QUESTION}], llm)
        return reply.text, threading.get_ident()

    text, loop_thread = asyncio.run(run())
    assert text == f"Noted {EMAIL}."
    assert seen["thread"] != loop_thread and EMAIL not in str(seen["sent"])


def test_chat_accepts_partials_callable_objects_and_lambdas(gw: Gateway) -> None:
    async def answer(prefix: str, messages: list[Message]) -> str:
        assert EMAIL not in _text_of(messages)
        return f"{prefix} [EMAIL_1]"

    class Client:
        async def __call__(self, messages: list[Message]) -> str:
            return await answer("object", messages)

    async def run() -> list[str]:
        agw = AsyncGateway(gw)
        messages = [{"role": "user", "content": QUESTION}]
        return [
            (await agw.chat(messages, functools.partial(answer, "partial"))).text,
            (await agw.chat(messages, Client())).text,
            (await agw.chat(messages, lambda m: answer("lambda", m))).text,
        ]

    assert asyncio.run(run()) == [f"partial {EMAIL}", f"object {EMAIL}", f"lambda {EMAIL}"]


def test_chat_with_the_async_http_client(gw: Gateway) -> None:
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "We wrote to [EMAIL_1]."}}]})

    async def run() -> str:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = AsyncOpenAICompatible("https://llm.test/v1", "m", client=client)
        reply = await AsyncGateway(gw).chat([{"role": "user", "content": QUESTION}], llm)
        await client.aclose()
        return reply.text

    assert asyncio.run(run()) == f"We wrote to {EMAIL}."
    assert EMAIL.encode() not in bodies[0] and PAN.encode() not in bodies[0]


def test_errors_from_the_llm_and_from_the_gateway_come_through(gw: Gateway) -> None:
    class Boom(RuntimeError):
        pass

    async def failing(messages: list[Message]) -> str:
        raise Boom("no answer")

    async def run() -> None:
        agw = AsyncGateway(gw)
        with pytest.raises(Boom):
            await agw.chat([{"role": "user", "content": QUESTION}], failing)
        with pytest.raises(EgressBlocked):
            await agw.guard(f"PAN {PAN}")
        await agw.guard("PAN [PAN_1]")

    asyncio.run(run())


def test_redact_restore_and_forget_round_trip(gw: Gateway) -> None:
    async def run() -> None:
        agw = AsyncGateway(gw)
        assert agw.gateway is gw
        r = await agw.redact(QUESTION, lang="en")
        assert EMAIL not in r.text and "[EMAIL_1]" in r.text
        back = await agw.restore(r.request_id, "Sent to [EMAIL_1].")
        assert back.text == f"Sent to {EMAIL}."
        await agw.forget(r.request_id)
        with pytest.raises(KeyError):
            await agw.restore(r.request_id, "Sent to [EMAIL_1].")

    asyncio.run(run())


def test_sixteen_concurrent_redacts_match_sequential_calls(gw: Gateway) -> None:
    texts = [
        f"Customer {i}: email user{i}@example.test, PAN {PAN}, second email other{i}@example.test." for i in range(16)
    ]
    expected = [gw.redact(t).text for t in texts]

    async def run() -> list[str]:
        agw = AsyncGateway(gw)
        results = await asyncio.gather(*(agw.redact(t) for t in texts))
        assert len({r.request_id for r in results}) == 16
        return [r.text for r in results]

    assert asyncio.run(run()) == expected
    assert all("@example.test" not in t for t in expected)


def test_the_event_loop_keeps_running_while_the_llm_blocks(gw: Gateway) -> None:
    def slow(messages: list[Message]) -> str:
        time.sleep(0.3)
        return "done"

    async def run() -> int:
        ticks = 0
        task = asyncio.ensure_future(AsyncGateway(gw).chat([{"role": "user", "content": QUESTION}], slow))
        while not task.done():
            await asyncio.sleep(0.01)
            ticks += 1
        assert (await task).text == "done"
        return ticks

    assert asyncio.run(run()) >= 5


def test_cancelling_chat_cancels_the_async_llm_call(gw: Gateway) -> None:
    state = {"started": False, "cancelled": False}

    async def never(messages: list[Message]) -> str:
        state["started"] = True
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise
        return "late"

    async def run() -> None:
        task = asyncio.ensure_future(AsyncGateway(gw).chat([{"role": "user", "content": QUESTION}], never))
        while not state["started"]:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        for _ in range(100):
            if state["cancelled"]:
                break
            await asyncio.sleep(0.01)

    asyncio.run(run())
    assert state["cancelled"]
