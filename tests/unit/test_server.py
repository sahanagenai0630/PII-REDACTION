"""The HTTP service (privacy_gateway/server.py) on the rules detector with a fake upstream LLM. Made-up values."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from privacy_gateway import Gateway
from privacy_gateway.server import ConfigError, Settings, create_app

LETTER = "Please update my records. PAN ABCPN1234F, mobile +91 98765 43210, email priya.nair@example.com."
SECRETS = ("ABCPN1234F", "98765", "priya.nair")
KEY = {"Authorization": "Bearer caller-key"}


class Upstream:
    """Records what the LLM would receive and answers with a canned chat completion."""

    def __init__(self, answer: Callable[[dict[str, Any]], dict[str, Any]] | None = None, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.bodies: list[dict[str, Any]] = []
        self._answer = answer or (lambda body: {"role": "assistant", "content": "We will write to [EMAIL_1]."})
        self._status = status
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        self.bodies.append(body)
        if self._status != 200:
            return httpx.Response(self._status, text="upstream says: " + json.dumps(body))
        reply = {"id": "cmpl-1", "object": "chat.completion", "model": body["model"]}
        reply["choices"] = [{"index": 0, "finish_reason": "stop", "message": self._answer(body)}]
        return httpx.Response(200, json=reply)


def make(upstream: Upstream | None = None, **settings: Any) -> tuple[TestClient, Upstream]:
    up = upstream or Upstream()
    cfg = Settings(
        **{
            "upstream_url": "https://llm.test/v1",
            "upstream_api_key": "upstream-key",
            "api_keys": ("caller-key",),
            **settings,
        }
    )
    return TestClient(create_app(cfg, Gateway("rules"), up.client)), up


def chat(client: TestClient, messages: list[dict[str, Any]], **extra: Any) -> httpx.Response:
    return client.post("/v1/chat/completions", headers=KEY, json={"model": "m1", "messages": messages, **extra})


def test_chat_masks_the_request_and_restores_the_reply() -> None:
    client, up = make()
    r = chat(
        client,
        [{"role": "system", "content": "You answer for the bank."}, {"role": "user", "content": LETTER}],
        temperature=0,
    )
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"] == "We will write to priya.nair@example.com."
    wire = up.requests[0].content.decode()
    assert not any(s in wire for s in SECRETS) and "[PAN_1]" in wire
    assert up.bodies[0]["temperature"] == 0 and up.bodies[0]["stream"] is False
    assert up.requests[0].headers["authorization"] == "Bearer upstream-key"  # the caller's key never travels on
    assert r.headers["x-privacy-gateway-masked"] == "3" and r.headers["x-privacy-gateway-request-id"]


def test_the_callers_key_is_required_and_health_is_open() -> None:
    client, up = make()
    assert (
        client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 401
    )
    assert client.post("/v1/restore", headers={"Authorization": "Bearer wrong"}, json={}).status_code == 401
    assert up.requests == []
    # Changed on purpose: without a key /health says only whether the service is up. How it is set
    # up (detector, pack, vault) is shown to callers that hold a key.
    health = client.get("/health")
    assert health.status_code == 200 and health.json() == {"status": "ok"}
    assert client.get("/health", headers=KEY).json()["detector"] == "rules"


def test_it_will_not_start_without_keys_unless_told_to() -> None:
    with pytest.raises(ConfigError):
        create_app(Settings(), Gateway("rules"))
    create_app(Settings(no_auth=True), Gateway("rules"))


def test_images_are_refused_and_nothing_is_sent() -> None:
    client, up = make()
    parts = [
        {"type": "text", "text": "what is this?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}},
    ]
    r = chat(client, [{"role": "user", "content": parts}])
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_content"
    assert up.requests == []


def test_a_held_request_is_not_sent_unless_allowed() -> None:
    risky = [{"role": "user", "content": "Order 12345678 for Mr Whitfield is late."}]
    client, up = make()
    r = chat(client, risky)
    assert (
        r.status_code == 422 and r.json()["error"]["code"] == "held" and "leftover_scan" in r.json()["error"]["reasons"]
    )
    assert up.requests == []
    allowed, up2 = make(allow_held=True)
    assert chat(allowed, risky).status_code == 200 and len(up2.requests) == 1


def test_an_id_in_a_tool_definition_blocks_the_request() -> None:
    client, up = make()
    # Changed on purpose, twice. An ID in any string of a tool definition (a description, a default,
    # an enum value) is now masked like one in a system message: tests/unit/test_server_fixes.py.
    # What cannot be masked without changing the schema is a number, so an ID written as a number
    # still blocks the request, and the error names the field.
    schema = {"type": "object", "properties": {"card": {"type": "integer", "default": 4539148803436467}}}
    tools = [{"type": "function", "function": {"name": "lookup", "parameters": schema}}]
    r = chat(client, [{"role": "user", "content": "hello"}], tools=tools)
    assert (
        r.status_code == 422 and r.json()["error"]["code"] == "egress_blocked" and "CARD" in r.json()["error"]["types"]
    )
    assert r.json()["error"]["field"] == "tools"
    assert up.requests == []


def test_tool_calls_are_masked_on_the_way_out_and_restored_on_the_way_back() -> None:
    def answer(body: dict[str, Any]) -> dict[str, Any]:
        args = json.dumps({"to": "[EMAIL_1]", "note": "PAN [PAN_1] updated"})
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "c2", "type": "function", "function": {"name": "send_email", "arguments": args}}],
        }

    client, up = make(Upstream(answer))
    history = [
        {"role": "user", "content": LETTER},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "find", "arguments": json.dumps({"pan": "ABCPN1234F"})},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "c1", "content": json.dumps({"email": "priya.nair@example.com"})},
    ]
    r = chat(client, history)
    assert r.status_code == 200
    wire = up.requests[0].content.decode()
    assert not any(s in wire for s in SECRETS)
    assert json.loads(up.bodies[0]["messages"][1]["tool_calls"][0]["function"]["arguments"]) == {"pan": "[PAN_1]"}
    call = r.json()["choices"][0]["message"]["tool_calls"][0]["function"]
    assert json.loads(call["arguments"]) == {"to": "priya.nair@example.com", "note": "PAN ABCPN1234F updated"}


def test_stream_requests_get_one_restored_event() -> None:
    client, up = make()
    r = chat(client, [{"role": "user", "content": LETTER}], stream=True)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = [line[6:] for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunk = json.loads(events[0])
    assert chunk["object"] == "chat.completion.chunk"
    assert chunk["choices"][0]["delta"]["content"] == "We will write to priya.nair@example.com."
    assert up.bodies[0]["stream"] is False


def test_upstream_failures_do_not_echo_content() -> None:
    client, _ = make(Upstream(status=500))
    r = chat(client, [{"role": "user", "content": LETTER}])
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_error"
    assert "PAN" not in r.text and "upstream says" not in r.text


def test_the_model_name_can_be_fixed_by_the_operator() -> None:
    client, up = make(upstream_model="house-model")
    chat(client, [{"role": "user", "content": "hello"}])
    assert up.bodies[0]["model"] == "house-model"


def test_chat_without_an_upstream_says_so() -> None:
    client, _ = make(upstream_url=None)
    r = chat(client, [{"role": "user", "content": "hello"}])
    assert r.status_code == 503 and r.json()["error"]["code"] == "no_upstream"


def test_redact_restore_and_guard_endpoints() -> None:
    client, _ = make()
    red = client.post("/v1/redact", headers=KEY, json={"text": LETTER}).json()
    assert not any(s in red["text"] for s in SECRETS) and red["held"] is False
    assert {s["placeholder"] for s in red["spans"]} == {"[PAN_1]", "[PHONE_1]", "[EMAIL_1]"}
    assert "text" not in red["spans"][0]  # offsets and types only, never the values
    back = client.post("/v1/restore", headers=KEY, json={"request_id": red["request_id"], "text": "PAN [PAN_1]"})
    assert back.json()["text"] == "PAN ABCPN1234F"
    assert client.post("/v1/restore", headers=KEY, json={"request_id": "nope", "text": "[PAN_1]"}).status_code == 404
    assert client.post("/v1/guard", headers=KEY, json={"text": red["text"]}).status_code == 200
    blocked = client.post("/v1/guard", headers=KEY, json={"text": LETTER})
    assert blocked.status_code == 422 and "PAN" in blocked.json()["error"]["types"]
    assert client.post("/v1/redact", headers=KEY, content=b"not json").status_code == 400
    assert client.post("/v1/redact", headers=KEY, json={"text": ""}).status_code == 400
