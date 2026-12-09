"""The HTTP service forwards only what it masked or checked, bounds its work and forgets its maps.

Rules detector, a recording fake upstream, made-up values only.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from privacy_gateway import Gateway, server
from privacy_gateway.server import DROPPED_FIELDS, FORWARDED_FIELDS, Settings, create_app

EMAIL = "meera.iyer@example.com"
CARD = "4539 1488 0343 6467"
SSN = "536-90-4399"
PRIVATE = (EMAIL, CARD, SSN)
LETTER = f"Please write to {EMAIL} about card {CARD}."
KEY = {"Authorization": "Bearer caller-key"}
KEY2 = {"Authorization": "Bearer second-key"}

Handler = Callable[[httpx.Request], httpx.Response]


def completion(message: dict[str, Any]) -> httpx.Response:
    choice = {"index": 0, "finish_reason": "stop", "message": message}
    return httpx.Response(200, json={"id": "cmpl-1", "object": "chat.completion", "choices": [choice]})


class Upstream:
    """Records every request the LLM would receive and answers with `handler`."""

    def __init__(self, handler: Handler | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler or (lambda _: completion({"role": "assistant", "content": "Done for [EMAIL_1]."}))
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)

    @property
    def wire(self) -> str:
        return "\n".join(r.content.decode() for r in self.requests)

    @property
    def body(self) -> dict[str, Any]:
        sent: dict[str, Any] = json.loads(self.requests[-1].content)
        return sent


def make(handler: Handler | None = None, **settings: Any) -> tuple[TestClient, Upstream, Gateway]:
    up = Upstream(handler)
    gw = Gateway("rules")
    cfg = Settings(**{"upstream_url": "https://llm.test/v1", "api_keys": ("caller-key", "second-key"), **settings})
    # server errors come back as responses, so the tests can read the envelope
    return TestClient(create_app(cfg, gw, up.client), raise_server_exceptions=False), up, gw


def chat(client: TestClient, messages: list[dict[str, Any]], **extra: Any) -> httpx.Response:
    return client.post("/v1/chat/completions", headers=KEY, json={"model": "m1", "messages": messages, **extra})


def user(text: str = "hello") -> list[dict[str, Any]]:
    return [{"role": "user", "content": text}]


def code(r: httpx.Response) -> str:
    return str(r.json()["error"]["code"])


def stored(gw: Gateway) -> int:
    return len(gw.vault)  # type: ignore[arg-type]


# ---------------------------------------------------------------- message fields
def _tool_call(call_id: str = "c1", arguments: str = "{}") -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": call_id, "type": "function", "function": {"name": "find", "arguments": arguments}}],
    }


PLACEMENTS: dict[str, Callable[[str], dict[str, Any]]] = {
    "message name": lambda v: {"role": "user", "name": v, "content": "hello"},
    "extra key of a text part": lambda v: {"role": "user", "content": [{"type": "text", "text": "hello", "note": v}]},
    "tool-call id": lambda v: _tool_call(call_id=v),
    "refusal": lambda v: {"role": "assistant", "content": None, "refusal": v},
    "audio transcript": lambda v: {"role": "assistant", "content": None, "audio": {"id": "a1", "transcript": v}},
    "object-valued function_call arguments": lambda v: {
        "role": "assistant",
        "content": None,
        "function_call": {"name": "find", "arguments": {"value": v}},
    },
    "tool-call argument key": lambda v: _tool_call(arguments=json.dumps({v: "yes"})),
}


@pytest.mark.parametrize("value", PRIVATE)
@pytest.mark.parametrize("place", PLACEMENTS)
def test_a_private_value_in_any_message_field_never_reaches_the_llm(place: str, value: str) -> None:
    client, up, _ = make()
    r = chat(client, [{"role": "user", "content": "hello"}, PLACEMENTS[place](value)])
    assert r.status_code in (200, 400)
    if r.status_code == 400:
        assert up.requests == []
        assert code(r) in ("bad_request", "unsupported_content")
        assert value not in r.text  # the error does not repeat it either
    assert value not in up.wire and value.replace(" ", "") not in up.wire


def test_a_card_number_written_as_a_number_in_tool_arguments_is_masked() -> None:
    client, up, _ = make()
    number = int(CARD.replace(" ", ""))
    r = chat(client, [*user(), _tool_call(arguments=json.dumps({"card": number, "amount": 250}))])
    assert r.status_code in (200, 400)
    assert str(number) not in up.wire
    if r.status_code == 200:
        sent = json.loads(up.body["messages"][1]["tool_calls"][0]["function"]["arguments"])
        assert sent == {"card": "[CARD_1]", "amount": 250}


# ---------------------------------------------------------------- top-level fields
def test_user_and_metadata_are_dropped_not_forwarded() -> None:
    client, up, _ = make()
    r = chat(
        client,
        user(),
        user="Meera Iyer",
        metadata={"customer": "Meera Iyer", "address": "14 Rosewood Lane, Pune 411001"},
        store=True,
        safety_identifier="Meera Iyer",
        prompt_cache_key="iyer-14-rosewood",
        temperature=0.2,
    )
    assert r.status_code == 200
    assert not (DROPPED_FIELDS & set(up.body))
    assert "Iyer" not in up.wire and "Rosewood" not in up.wire and "iyer" not in up.wire
    assert up.body["temperature"] == 0.2


def test_only_the_allow_list_travels_on() -> None:
    client, up, _ = make()
    fields = {
        "temperature": 0,
        "top_p": 1,
        "n": 1,
        "max_tokens": 50,
        "max_completion_tokens": 50,
        "stop": ["END"],
        "seed": 7,
        "tool_choice": "auto",
        "presence_penalty": 0,
        "frequency_penalty": 0,
        "logprobs": False,
        "logit_bias": {"50256": -100},
        "parallel_tool_calls": True,
        "reasoning_effort": "low",
        "response_format": {"type": "json_object"},
        "tools": [{"type": "function", "function": {"name": "find", "parameters": {"type": "object"}}}],
    }
    assert chat(client, user(), **fields).status_code == 200
    assert set(up.body) == {"model", "messages", "stream", *fields}
    assert set(up.body) <= FORWARDED_FIELDS | {"messages", "stream"}


def test_an_unknown_field_is_refused_unless_the_operator_lists_it() -> None:
    client, up, _ = make()
    r = chat(client, user(), custom_flag="on")
    assert r.status_code == 400 and code(r) == "unsupported_parameter" and r.json()["error"]["param"] == "custom_flag"
    assert up.requests == []
    # a field name that is not a plain name is not repeated back
    odd = chat(client, user(), **{f"note {EMAIL}": 1})
    assert odd.status_code == 400 and EMAIL not in odd.text

    allowed, up2, _ = make(forward_fields=("custom_flag", "user"))
    assert chat(allowed, user(), custom_flag="on", user="team-7").status_code == 200
    assert up2.body["custom_flag"] == "on" and up2.body["user"] == "team-7"
    # Changed on purpose: text in a listed field is now masked with the rules, not only checked
    masked = chat(allowed, user(), custom_flag=f"reach me at {EMAIL}")
    assert masked.status_code == 200 and up2.body["custom_flag"] == "reach me at [EMAIL_1]"
    # a number cannot be masked, so a listed field is still read by the outgoing check
    blocked = chat(allowed, user(), custom_flag=int(CARD.replace(" ", "")))
    assert blocked.status_code == 422 and code(blocked) == "egress_blocked"
    assert blocked.json()["error"]["field"] == "custom_flag" and len(up2.requests) == 2


def test_a_field_with_the_wrong_type_cannot_carry_text() -> None:
    client, up, _ = make()
    for field, value in (("temperature", EMAIL), ("n", "two"), ("logprobs", "yes"), ("tool_choice", "Meera Iyer")):
        r = chat(client, user(), **{field: value})
        assert r.status_code == 400 and code(r) == "bad_request" and r.json()["error"]["param"] == field
        assert EMAIL not in r.text
    assert up.requests == []


def test_a_tool_description_is_masked_and_no_longer_blocks() -> None:
    client, up, _ = make()
    tools = [
        {
            "type": "function",
            "function": {
                "name": "send_email",
                "description": f"Send an email, for example to {EMAIL}.",
                "parameters": {
                    "type": "object",
                    "properties": {"to": {"type": "string", "description": f"Recipient such as {EMAIL}"}},
                },
            },
        }
    ]
    schema = {"name": "reply", "description": f"A reply. Never mention {SSN}.", "schema": {"type": "object"}}
    r = chat(
        client, user(f"Write to {EMAIL}"), tools=tools, response_format={"type": "json_schema", "json_schema": schema}
    )
    assert r.status_code == 200
    assert EMAIL not in up.wire and SSN not in up.wire
    fn = up.body["tools"][0]["function"]
    assert fn["description"] == "Send an email, for example to [EMAIL_1]."
    assert fn["parameters"]["properties"]["to"]["description"] == "Recipient such as [EMAIL_1]"
    assert "[SSN_1]" in up.body["response_format"]["json_schema"]["description"]
    assert up.body["messages"][0]["content"] == "Write to [EMAIL_1]"  # one numbering for the whole request


def test_egress_blocked_names_the_field() -> None:
    client, up, _ = make()
    # Changed on purpose: an ID in a stop sequence is now masked (tests/unit/test_server_fixes.py),
    # so the field that still blocks is one that holds the ID as a number.
    tools = [{"type": "function", "function": {"name": "f", "parameters": {"default": int(CARD.replace(" ", ""))}}}]
    r = chat(client, user(), tools=tools)
    assert r.status_code == 422 and code(r) == "egress_blocked"
    assert r.json()["error"]["field"] == "tools" and "CARD" in r.json()["error"]["types"]
    assert CARD.replace(" ", "") not in r.text and up.requests == []


# ---------------------------------------------------------------- request handling
def test_a_chunked_upload_is_refused_without_reading_it_all() -> None:
    client, _, _ = make()
    piece, pieces = b" " * 65_536, 80  # 5 MB in all, no Content-Length
    reads = 0
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal reads
        if reads >= pieces:
            return {"type": "http.disconnect"}
        reads += 1
        return {"type": "http.request", "body": piece, "more_body": reads < pieces}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/redact",
        "raw_path": b"/v1/redact",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"authorization", b"Bearer caller-key"), (b"transfer-encoding", b"chunked")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    asyncio.run(client.app(scope, receive, send))  # type: ignore[arg-type]
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    assert start["status"] == 413 and json.loads(body)["error"]["code"] == "too_large"
    assert reads <= 2_000_000 // len(piece) + 2  # it stopped at the limit: about 31 of the 80 pieces


def test_a_declared_length_over_the_limit_or_not_a_number() -> None:
    client, _, _ = make(max_body_bytes=1000)
    big = client.post("/v1/redact", headers=KEY, json={"text": "x" * 2000})
    assert big.status_code == 413 and code(big) == "too_large" and big.json()["error"]["limit"] == 1000
    bad = client.post("/v1/redact", headers={**KEY, "Content-Length": "abc"}, content=b'{"text": "hello"}')
    assert bad.status_code == 400 and code(bad) == "bad_request"


@pytest.mark.parametrize("raw", ["Bearer ké".encode(), "Bearer ké".encode("latin-1"), b"Bearer", b"caller-key", b""])
def test_a_wrong_key_is_401_whatever_bytes_it_holds(raw: bytes) -> None:
    client, up, _ = make()
    r = client.post("/v1/restore", headers={"Authorization": raw}, json={"request_id": "x", "text": "y"})
    assert r.status_code == 401 and code(r) == "invalid_api_key" and r.headers["www-authenticate"] == "Bearer"
    assert up.requests == []


def test_a_key_with_non_ascii_characters_works_when_it_is_the_right_one() -> None:
    client, _, _ = make(api_keys=("clé-secrète",))
    ok = client.post("/v1/guard", headers={"Authorization": "Bearer clé-secrète".encode()}, json={"text": "hello"})
    assert ok.status_code == 200


def test_every_response_says_no_store() -> None:
    client, _, gw = make()
    responses = [
        client.get("/health"),
        client.post("/v1/redact", headers=KEY, json={"text": LETTER}),
        chat(client, user()),
        chat(client, user(), stream=True),
        client.post("/v1/redact", json={"text": LETTER}),  # 401
        client.get("/nope", headers=KEY),  # 404
        client.get("/v1/redact", headers=KEY),  # 405
        client.post("/v1/redact", headers=KEY, content=b"not json"),  # 400
    ]
    gw.redact = None  # type: ignore[assignment,method-assign]  # the next call fails inside the service
    responses.append(client.post("/v1/redact", headers=KEY, json={"text": LETTER}))
    assert [r.status_code for r in responses] == [200, 200, 200, 200, 401, 404, 405, 400, 500]
    for r in responses:
        assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"


def test_unknown_paths_wrong_methods_and_crashes_use_the_error_envelope(caplog: pytest.LogCaptureFixture) -> None:
    client, _, gw = make()
    missing = client.get("/v2/anything", headers=KEY)
    assert missing.status_code == 404 and code(missing) == "not_found"
    wrong = client.get("/v1/chat/completions", headers=KEY)
    assert wrong.status_code == 405 and code(wrong) == "method_not_allowed" and "POST" in wrong.headers["allow"]
    for r in (missing, wrong):
        assert r.json()["error"]["type"] == "privacy_gateway_error"

    def explode(*_: Any, **__: Any) -> Any:
        raise RuntimeError(f"could not handle {EMAIL}")

    gw.redact = explode  # type: ignore[method-assign]
    with caplog.at_level(logging.DEBUG):
        crashed = client.post("/v1/redact", headers=KEY, json={"text": LETTER})
    assert crashed.status_code == 500 and code(crashed) == "internal_error"
    assert EMAIL not in crashed.text and EMAIL not in caplog.text and "RuntimeError" in caplog.text


# ---------------------------------------------------------------- work limits
def test_text_over_the_limit_is_refused_before_the_detector_runs() -> None:
    client, up, gw = make(max_text_chars=200)
    called: list[str] = []

    def fail(*_: Any, **__: Any) -> Any:
        called.append("detector")
        raise AssertionError("the detector must not run")

    gw.redact = gw.conversation = gw.guard = fail  # type: ignore[method-assign,assignment]
    long = "word " * 60
    tool = {"type": "function", "function": {"name": "find", "description": long}}
    responses = [
        client.post("/v1/redact", headers=KEY, json={"text": long}),
        client.post("/v1/guard", headers=KEY, json={"text": long}),
        chat(client, user(long)),
        chat(client, [*user("a" * 150), *user("b" * 150)]),
        chat(client, [*user(), _tool_call(arguments=json.dumps({"note": long}))]),
        chat(client, user(), tools=[tool]),
    ]
    for r in responses:
        assert r.status_code == 413 and code(r) == "too_large"
        assert r.json()["error"]["limit"] == 200 and r.json()["error"]["unit"] == "characters"
    assert called == [] and up.requests == []


def test_a_request_that_cannot_start_in_time_gets_429_busy() -> None:
    client, _, gw = make(max_concurrency=1, queue_seconds=0.2)
    started, finish = threading.Event(), threading.Event()
    real = gw.redact

    def slow(*args: Any, **kwargs: Any) -> Any:
        started.set()
        assert finish.wait(10)
        return real(*args, **kwargs)

    gw.redact = slow  # type: ignore[method-assign]
    first: list[httpx.Response] = []
    worker = threading.Thread(
        target=lambda: first.append(client.post("/v1/redact", headers=KEY, json={"text": LETTER}))
    )
    worker.start()
    try:
        assert started.wait(10)
        second = client.post("/v1/redact", headers=KEY, json={"text": "hello"})
        assert second.status_code == 429 and code(second) == "busy"
        assert int(second.headers["retry-after"]) >= 1
    finally:
        finish.set()
        worker.join(10)
    assert first[0].status_code == 200
    # the slot is free again
    assert client.post("/v1/redact", headers=KEY, json={"text": "hello"}).status_code == 200


# ---------------------------------------------------------------- placeholder maps
RISKY = "Order 12345678 for Mr Whitfield is late."


def test_no_map_is_left_after_a_chat_a_failure_or_a_hold() -> None:
    client, _, gw = make()
    ok = chat(client, user(LETTER))
    assert ok.status_code == 200 and EMAIL in ok.json()["choices"][0]["message"]["content"]
    assert stored(gw) == 0

    failing, _, gw2 = make(lambda _: httpx.Response(502, text="bad gateway"))
    assert chat(failing, user(LETTER)).status_code == 502 and stored(gw2) == 0

    unreachable, _, gw3 = make(lambda request: (_ for _ in ()).throw(httpx.ConnectError("down", request=request)))
    down = chat(unreachable, user(LETTER))
    assert down.status_code == 502 and code(down) == "upstream_unreachable" and stored(gw3) == 0

    held = chat(client, user(RISKY))
    assert held.status_code == 422 and code(held) == "held" and stored(gw) == 0
    error = held.json()["error"]
    assert "request_id" not in error and error["hint"] and "leftover_scan" in error["reasons"]


def test_keep_maps_keeps_them_for_a_later_restore() -> None:
    client, _, gw = make(keep_maps=True)
    r = chat(client, user(LETTER))
    assert r.status_code == 200 and stored(gw) == 1
    rid = r.headers["x-privacy-gateway-request-id"]
    back = client.post("/v1/restore", headers=KEY, json={"request_id": rid, "text": "Card [CARD_1]"})
    assert back.json()["text"] == f"Card {CARD}"

    held = chat(client, user(RISKY))
    assert held.status_code == 422 and stored(gw) == 2
    held_id = held.json()["error"]["request_id"]
    assert client.post("/v1/forget", headers=KEY, json={"request_id": held_id}).status_code == 200
    assert stored(gw) == 1


def test_allow_held_can_name_the_reasons_that_may_go() -> None:
    client, up, _ = make(allow_held=("long_digit_run",))
    assert chat(client, user("Order 12345678 is late.")).status_code == 200
    # a second kind that was not named still stops the request
    both = chat(client, user("Order 12345678 is late, ask at desk@branch"))
    assert both.status_code == 422 and "email_or_upi_like" in both.json()["error"]["leftovers"]
    assert len(up.requests) == 1


def test_a_map_belongs_to_the_key_that_made_it() -> None:
    client, _, gw = make()
    red = client.post("/v1/redact", headers=KEY, json={"text": LETTER}).json()
    ask = {"request_id": red["request_id"], "text": "Write to [EMAIL_1]"}
    other = client.post("/v1/restore", headers=KEY2, json=ask)
    assert other.status_code == 404 and code(other) == "unknown_request" and EMAIL not in other.text
    assert client.post("/v1/forget", headers=KEY2, json={"request_id": red["request_id"]}).status_code == 404
    assert client.delete(f"/v1/requests/{red['request_id']}", headers=KEY2).status_code == 404
    assert stored(gw) == 1
    assert client.post("/v1/restore", headers=KEY, json=ask).json()["text"] == f"Write to {EMAIL}"


def test_forget_endpoints_remove_the_map() -> None:
    client, _, gw = make()
    first = client.post("/v1/redact", headers=KEY, json={"text": LETTER}).json()["request_id"]
    second = client.post("/v1/redact", headers=KEY, json={"text": LETTER}).json()["request_id"]
    assert stored(gw) == 2
    gone = client.post("/v1/forget", headers=KEY, json={"request_id": first})
    assert gone.status_code == 200 and gone.json() == {"forgotten": True} and stored(gw) == 1
    assert client.delete(f"/v1/requests/{second}", headers=KEY).status_code == 200 and stored(gw) == 0
    again = client.delete(f"/v1/requests/{second}", headers=KEY)
    assert again.status_code == 404 and code(again) == "unknown_request"
    lost = client.post("/v1/restore", headers=KEY, json={"request_id": first, "text": "[EMAIL_1]"})
    assert lost.status_code == 404


# ---------------------------------------------------------------- replies and upstream errors
def test_upstream_rate_limits_keep_a_valid_retry_after_and_no_upstream_text() -> None:
    limited = httpx.Response(429, headers={"retry-after": "7"}, text=f"slow down, {EMAIL}")
    client, _, _ = make(lambda _: limited)
    r = chat(client, user(LETTER))
    assert r.status_code == 429 and code(r) == "upstream_rate_limited" and r.headers["retry-after"] == "7"
    assert r.json()["error"]["upstream_status"] == 429 and "slow down" not in r.text and EMAIL not in r.text

    odd, _, _ = make(lambda _: httpx.Response(429, headers={"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}))
    assert "retry-after" not in chat(odd, user()).headers

    busy, _, _ = make(lambda _: httpx.Response(503, headers={"retry-after": "30"}, text="overloaded"))
    r = chat(busy, user())
    assert r.status_code == 503 and code(r) == "upstream_unavailable" and r.headers["retry-after"] == "30"

    other, _, _ = make(lambda _: httpx.Response(400, text=f"invalid prompt: {LETTER}"))
    r = chat(other, user(LETTER))
    assert r.status_code == 502 and code(r) == "upstream_error" and r.json()["error"]["upstream_status"] == 400
    assert "invalid prompt" not in r.text


MALFORMED: list[Any] = [
    {"role": "assistant", "content": None, "tool_calls": ["bad"]},
    {"role": "assistant", "content": None, "tool_calls": "bad"},
    {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "function": "bad"}]},
    {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "function": {"name": "f", "arguments": 5}}]},
    {"role": "assistant", "content": 5},
    {"role": "assistant", "content": ["bad"]},
    {"role": "assistant", "content": None, "function_call": "bad"},
    "bad",
]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("message", MALFORMED)
def test_a_malformed_reply_is_502_not_a_crash(message: Any, stream: bool) -> None:
    client, _, gw = make(lambda _: completion(message))
    r = chat(client, user(LETTER), stream=stream)
    assert r.status_code == 502 and code(r) == "upstream_error" and stored(gw) == 0


def test_text_parts_reasoning_and_refusal_are_restored() -> None:
    message = {
        "role": "assistant",
        "content": [{"type": "text", "text": "I wrote to [EMAIL_1]."}, {"type": "text", "text": " Card [CARD_1]."}],
        "reasoning_content": "The user gave [EMAIL_1].",
        "refusal": "I cannot share [CARD_1] with [NAME_9] or [EMAIL].",
    }
    client, _, _ = make(lambda _: completion(message))
    r = chat(client, user(LETTER))
    got = r.json()["choices"][0]["message"]
    assert [p["text"] for p in got["content"]] == [f"I wrote to {EMAIL}.", f" Card {CARD}."]
    assert got["reasoning_content"] == f"The user gave {EMAIL}."
    assert got["refusal"] == f"I cannot share {CARD} with [NAME_9] or [EMAIL]."
    assert r.headers["x-privacy-gateway-unrestored"] == "2"  # one invented, one without a number

    streamed = chat(client, user(LETTER), stream=True)
    chunk = json.loads(streamed.text.split("data: ")[1])
    assert chunk["choices"][0]["delta"]["content"] == f"I wrote to {EMAIL}. Card {CARD}."
    assert streamed.headers["x-privacy-gateway-unrestored"] == "2"


def test_the_unrestored_header_is_zero_for_a_clean_reply() -> None:
    client, _, _ = make()
    assert chat(client, user(LETTER)).headers["x-privacy-gateway-unrestored"] == "0"


# ---------------------------------------------------------------- endpoints and health
def test_models_come_from_the_setting_or_from_the_upstream_reduced_to_ids() -> None:
    fixed, up, _ = make(upstream_model="house-model")
    r = fixed.get("/v1/models", headers=KEY)
    assert r.status_code == 200 and [m["id"] for m in r.json()["data"]] == ["house-model"] and up.requests == []

    listing = {"object": "list", "data": [{"id": "m1", "owned_by": "acme", "note": EMAIL}, {"id": "m2"}, {"x": 1}]}
    client, up, _ = make(lambda _: httpx.Response(200, json=listing), upstream_api_key="upstream-key")
    r = client.get("/v1/models", headers=KEY)
    assert r.status_code == 200 and r.json()["object"] == "list"
    assert [m["id"] for m in r.json()["data"]] == ["m1", "m2"] and EMAIL not in r.text and "acme" not in r.text
    assert str(up.requests[0].url) == "https://llm.test/v1/models"
    assert up.requests[0].headers["authorization"] == "Bearer upstream-key"

    none, _, _ = make(upstream_url=None)
    r = none.get("/v1/models", headers=KEY)
    assert r.status_code == 503 and code(r) == "no_upstream"

    broken, _, _ = make(lambda _: httpx.Response(200, json={"data": "bad"}))
    assert broken.get("/v1/models", headers=KEY).status_code == 502


@pytest.mark.parametrize("path", ["/v1/embeddings", "/v1/completions", "/v1/responses"])
def test_other_openai_endpoints_are_refused_not_passed_through(path: str) -> None:
    client, up, _ = make()
    r = client.post(path, headers=KEY, json={"model": "m1", "input": LETTER, "prompt": LETTER})
    assert r.status_code == 404 and code(r) == "unsupported_endpoint" and up.requests == []


def test_health_says_little_without_a_key_and_more_with_one() -> None:
    client, _, _ = make()
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health", headers={"Authorization": "Bearer wrong"}).json() == {"status": "ok"}
    full = client.get("/health", headers=KEY).json()
    assert full["status"] == "ok" and full["detector"] == "rules" and full["checker"] == "off"
    assert full["vault"] == "memory" and full["upstream_configured"] is True and full["model_loaded"] in (True, False)
    assert set(full) == {
        "status",
        "version",
        "detector",
        "model_loaded",
        "pack",
        "vault",
        "hold_profile",
        "upstream_configured",
        "checker",
    }


def test_health_reports_the_checker_when_it_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from privacy_gateway.engine import escalate

    monkeypatch.setattr(escalate, "checker_status", lambda: "unreachable", raising=False)
    client, _, gw = make()
    gw.system = "D"  # as a hybrid gateway with the checker would be
    assert client.get("/health", headers=KEY).json()["checker"] == "unreachable"


def test_a_plain_http_upstream_outside_the_private_network_is_warned_about(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="privacy_gateway.server"):
        make(upstream_url="https://llm.example.com/v1")
        make(upstream_url="http://127.0.0.1:11434/v1")
        make(upstream_url="http://10.0.0.5:8000/v1")
        make(upstream_url="http://ollama:11434/v1")
        assert caplog.records == []
        make(upstream_url="http://llm.example.com/v1")
    assert len(caplog.records) == 1 and "llm.example.com" in caplog.text and "PG_UPSTREAM_URL" in caplog.text


# ---------------------------------------------------------------- the reference documents match the code
DOCS = Path(__file__).resolve().parents[2] / "docs" / "component"
SERVER_SOURCE = Path(server.__file__).read_text(encoding="utf-8")
# every code the service can answer with: its own, and the two the shared message module raises
CODES = set(re.findall(r'(?:_Refused|_error)\(\s*(?:e\.status_code|\d{3}),\s*"([a-z_]+)"', SERVER_SOURCE)) | {
    "bad_request",
    "unsupported_content",
}


def _routes(client: TestClient) -> set[tuple[str, str]]:
    found = set()
    for route in client.app.routes:  # type: ignore[attr-defined]
        for method in getattr(route, "methods", None) or ():
            if method not in ("HEAD", "OPTIONS"):
                found.add((method, route.path))
    return found


def test_the_api_reference_lists_every_route_and_error_code() -> None:
    client, _, _ = make()
    text = (DOCS / "http-api.md").read_text(encoding="utf-8")
    table = text.split("## Errors")[1].split("## Limits")[0]
    assert set(re.findall(r"^\| \d{3} \| `([a-z_]+)` \|", table, flags=re.M)) | {"http_error"} == CODES
    assert "`http_error`" in table
    for method, path in _routes(client):
        assert f"`{path}`" in text and method in text
    for name in sorted(FORWARDED_FIELDS | DROPPED_FIELDS):
        assert f"`{name}`" in text
    for variable in set(re.findall(r"\bPG_[A-Z_]+\b", server.__doc__ or "")):
        assert variable in text, variable


def test_the_openapi_file_lists_every_route_and_error_code() -> None:
    yaml = pytest.importorskip("yaml")
    client, _, _ = make()
    spec = yaml.safe_load((DOCS / "openapi.yaml").read_text(encoding="utf-8"))
    methods = ("get", "post", "put", "patch", "delete")
    documented = {(m.upper(), path) for path, item in spec["paths"].items() for m in item if m in methods}
    assert documented == _routes(client)
    error = spec["components"]["schemas"]["Error"]["properties"]["error"]["properties"]
    assert set(error["code"]["enum"]) == CODES
    request = spec["components"]["schemas"]["ChatRequest"]["properties"]
    assert set(request) == FORWARDED_FIELDS | DROPPED_FIELDS | {"messages", "stream", "stream_options"}
