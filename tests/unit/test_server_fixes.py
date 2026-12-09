"""The HTTP service after the review: forwarded text is masked, work is bounded, keys are real keys.

Rules detector, a recording fake upstream, made-up values only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from privacy_gateway import Gateway, server
from privacy_gateway.config import ConfigError
from privacy_gateway.server import MIN_TEXT_CHARS, Settings, create_app

ROOT = Path(__file__).resolve().parents[2]
PAN = "ABCPN1234F"
CARD = "4111 1111 1111 1111"
NAME = "Eleanor Whitfield"
LETTER = f"Dear {NAME}, your PAN {PAN} is on file."
CALLER_KEY = "made-up-caller-key-one"
KEY = {"Authorization": f"Bearer {CALLER_KEY}"}


def completion(message: dict[str, Any]) -> httpx.Response:
    choice = {"index": 0, "finish_reason": "stop", "message": message}
    return httpx.Response(200, json={"id": "cmpl-1", "object": "chat.completion", "choices": [choice]})


class Upstream:
    def __init__(self, message: dict[str, Any] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.message = message or {"role": "assistant", "content": "Done."}
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return completion(json.loads(json.dumps(self.message)))

    @property
    def body(self) -> dict[str, Any]:
        sent: dict[str, Any] = json.loads(self.requests[-1].content)
        return sent


def make(
    message: dict[str, Any] | None = None, gateway: Gateway | None = None, **settings: Any
) -> tuple[TestClient, Upstream, Gateway]:
    up = Upstream(message)
    gw = gateway or Gateway("rules")
    cfg = Settings(**{"upstream_url": "https://llm.test/v1", "api_keys": (CALLER_KEY,), **settings})
    return TestClient(create_app(cfg, gw, up.client), raise_server_exceptions=False), up, gw


def chat(client: TestClient, messages: list[dict[str, Any]], **extra: Any) -> httpx.Response:
    return client.post("/v1/chat/completions", headers=KEY, json={"model": "m1", "messages": messages, **extra})


def user(text: str = "hello") -> list[dict[str, Any]]:
    return [{"role": "user", "content": text}]


def code(r: httpx.Response) -> str:
    return str(r.json()["error"]["code"])


# ---------------------------------------------------------------- forwarded fields are masked
def test_a_stop_sequence_is_masked_like_the_message_it_belongs_to() -> None:
    client, up, _ = make()
    r = chat(client, user(LETTER), stop=[f"\n{NAME}:", f"PAN {PAN}", "\nUser:"])
    assert r.status_code == 200
    assert up.body["messages"][0]["content"] == "Dear [NAME_1], your PAN [PAN_1] is on file."
    # the name is hidden in the stop sequence too, and the sequence now matches what the LLM reads
    assert up.body["stop"] == ["\n[NAME_1]:", "PAN [PAN_1]", "\nUser:"]
    assert NAME not in up.requests[-1].content.decode() and PAN not in up.requests[-1].content.decode()


def test_every_string_of_a_tool_definition_is_masked_and_its_name_is_kept() -> None:
    client, up, _ = make()
    parameters = {
        "type": "object",
        "properties": {
            "holder": {"type": "string", "enum": [NAME, "other"], "default": f"{NAME}, PAN {PAN}"},
            "card": {"type": "string", "description": f"The card, for example {CARD}", "examples": [f"x\n{CARD}"]},
        },
        "required": ["holder"],
    }
    tools = [{"type": "function", "function": {"name": "lookup_holder", "parameters": parameters}}]
    choice = {"type": "function", "function": {"name": "lookup_holder"}}
    schema = {"type": "json_schema", "json_schema": {"name": "answer", "schema": {"const": f"mail {NAME}"}}}
    r = chat(client, user(LETTER), tools=tools, tool_choice=choice, response_format=schema)
    assert r.status_code == 200
    wire = up.requests[-1].content.decode()
    assert NAME not in wire and PAN not in wire and CARD not in wire
    sent = up.body["tools"][0]["function"]
    assert sent["name"] == "lookup_holder" and up.body["tool_choice"] == choice
    holder, card = sent["parameters"]["properties"]["holder"], sent["parameters"]["properties"]["card"]
    assert holder == {"type": "string", "enum": ["[NAME_1]", "other"], "default": "[NAME_1], PAN [PAN_1]"}
    assert card["description"] == "The card, for example [CARD_1]" and card["examples"] == ["x\n[CARD_1]"]
    assert sent["parameters"]["required"] == ["holder"] and sent["parameters"]["type"] == "object"
    assert up.body["response_format"]["json_schema"] == {"name": "answer", "schema": {"const": "mail [NAME_1]"}}


def test_a_function_name_with_a_private_detail_is_refused() -> None:
    client, up, _ = make()
    tools = [{"type": "function", "function": {"name": f"lookup_{PAN}", "parameters": {}}}]
    r = chat(client, user(), tools=tools)
    assert r.status_code == 400 and code(r) == "unsupported_content" and r.json()["error"]["param"] == "tools"
    assert PAN not in r.text and up.requests == []
    spaced = [{"type": "function", "function": {"name": "not a name", "parameters": {}}}]
    assert chat(client, user(), tools=spaced).status_code == 400


def test_an_id_after_a_line_break_in_an_operator_field_never_reaches_the_llm() -> None:
    client, up, _ = make(forward_fields=("prediction",))
    text = f"Customer details\nPAN:\t{PAN}\nCard:\t{CARD}\nSSN:\n536-22-1234"
    r = chat(client, user(), prediction={"type": "content", "content": text})
    assert r.status_code in (200, 422)  # masked and sent, or held; never sent as written
    for request in up.requests:
        wire = request.content.decode()
        assert PAN not in wire and CARD not in wire and "536-22-1234" not in wire
    if r.status_code == 200:
        assert up.body["prediction"]["content"] == "Customer details\nPAN:\t[PAN_1]\nCard:\t[CARD_1]\nSSN:\n[SSN_1]"


def test_logit_bias_keys_and_the_model_name_cannot_carry_text() -> None:
    client, up, _ = make()
    r = chat(client, user(), logit_bias={f"My name is {NAME}": 1})
    assert r.status_code == 400 and code(r) == "bad_request" and r.json()["error"]["param"] == "logit_bias"
    assert chat(client, user(), logit_bias={"50256": -100, "1234": 2.5}).status_code == 200
    bad = client.post(
        "/v1/chat/completions", headers=KEY, json={"model": f"{NAME} lives at 12 Baker Street", "messages": user()}
    )
    assert bad.status_code == 400 and bad.json()["error"]["param"] == "model" and NAME not in bad.text
    for model in ("gpt-4o-mini", "meta-llama/Llama-3.1-8B-Instruct", "ft:base:org::abc123", "llama3.2:3b"):
        ok = client.post("/v1/chat/completions", headers=KEY, json={"model": model, "messages": user()})
        assert ok.status_code == 200 and up.body["model"] == model


def test_remask_known_can_be_switched_off_by_the_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    messages = [*user(LETTER), {"role": "user", "content": "I asked Eleanor about it."}]
    client, up, _ = make()
    assert chat(client, messages).status_code == 200
    assert up.body["messages"][1]["content"] == "I asked [NAME_1] about it."
    off, up_off, _ = make(remask_known=False)
    assert chat(off, messages).status_code == 200
    assert up_off.body["messages"][1]["content"] == "I asked Eleanor about it."

    for name in ("PG_NO_AUTH", "PG_API_KEYS", "PG_API_KEYS_FILE", "PG_REMASK_KNOWN", "PG_UPSTREAM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PG_DETECTOR", "rules")
    monkeypatch.setenv("PG_API_KEYS", CALLER_KEY)
    assert Settings.from_env().remask_known is True
    monkeypatch.setenv("PG_REMASK_KNOWN", "false")
    assert Settings.from_env().remask_known is False
    monkeypatch.setenv("PG_REMASK_KNOWN", "sometimes")
    with pytest.raises(ConfigError, match="PG_REMASK_KNOWN"):
        Settings.from_env()


# ---------------------------------------------------------------- history sent back by a client
def test_a_reply_message_can_be_sent_back_as_history() -> None:
    """Providers add empty fields to the assistant message; the usual client appends it as it came."""
    reply = {
        "role": "assistant",
        "content": "I wrote to [NAME_1].",
        "refusal": None,
        "annotations": [],
        "audio": None,
        "function_call": None,
        "tool_calls": None,
        "reasoning": "The customer is [NAME_1].",
    }
    client, up, _ = make(reply)
    first = chat(client, user(LETTER))
    assert first.status_code == 200
    returned = first.json()["choices"][0]["message"]
    assert returned["content"] == f"I wrote to {NAME}." and returned["annotations"] == []
    second = chat(client, [*user(LETTER), returned, {"role": "user", "content": "Thanks."}])
    assert second.status_code == 200
    history = up.body["messages"][1]
    assert history["content"] == "I wrote to [NAME_1]." and history["reasoning"] == "The customer is [NAME_1]."
    assert "annotations" not in history and "audio" not in history


def test_a_tool_round_trip_with_random_ids_is_never_refused() -> None:
    client, up, _ = make()
    rng = random.Random(7)
    for i in range(300):
        u = uuid.UUID(int=rng.getrandbits(128), version=4)
        call_id = (f"chatcmpl-tool-{u.hex}", str(u), u.hex)[i % 3]
        call = {"id": call_id, "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        messages = [
            *user(),
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call_id, "content": "found"},
        ]
        r = chat(client, messages)
        assert r.status_code == 200, (call_id, r.text)
    assert up.body["messages"][2]["tool_call_id"] == call_id


# ---------------------------------------------------------------- bounded work
def test_restore_and_forget_run_in_a_worker_and_restore_has_a_text_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _, gw = make(max_text_chars=1000)
    threads: list[str] = []
    real_restore, real_forget = gw.restore, gw.forget

    def restore(*args: Any, **kwargs: Any) -> Any:
        threads.append(threading.current_thread().name)
        return real_restore(*args, **kwargs)

    def forget(*args: Any, **kwargs: Any) -> Any:
        threads.append(threading.current_thread().name)
        return real_forget(*args, **kwargs)

    monkeypatch.setattr(gw, "restore", restore)
    monkeypatch.setattr(gw, "forget", forget)
    rid = client.post("/v1/redact", headers=KEY, json={"text": f"PAN {PAN}"}).json()["request_id"]
    r = client.post("/v1/restore", headers=KEY, json={"request_id": rid, "text": "It is [PAN_1]."})
    assert r.status_code == 200 and r.json()["text"] == f"It is {PAN}."
    assert client.post("/v1/forget", headers=KEY, json={"request_id": rid}).status_code == 200
    # the service's own worker threads, not the event loop: /health keeps answering meanwhile
    assert len(threads) == 2 and all(name.startswith("privacy-gateway") for name in threads)

    long = client.post("/v1/restore", headers=KEY, json={"request_id": rid, "text": "[" + " " * 1000})
    assert long.status_code == 413 and code(long) == "too_large" and long.json()["error"]["unit"] == "characters"
    assert len(threads) == 2  # refused before any work


def test_the_text_limit_counts_tool_definitions_and_stop_sequences() -> None:
    client, up, _ = make(max_text_chars=500)
    tools = [{"type": "function", "function": {"name": "f", "parameters": {"enum": ["word " * 120]}}}]
    r = chat(client, user(), tools=tools)
    assert r.status_code == 413 and code(r) == "too_large" and up.requests == []
    assert chat(client, user(), stop=["x" * 501]).status_code == 413
    assert chat(client, user(), stop=["x" * 100]).status_code == 200


def test_with_the_name_model_every_text_counts_as_a_detector_run() -> None:
    """Thousands of one-word messages are few characters and many model runs: the limit counts the runs."""
    messages = [{"role": "user", "content": "ok"} for _ in range(300)]
    rules, up, _ = make()
    assert chat(rules, messages).status_code == 200  # the rules cost per character: 600 characters

    hybrid_like = Gateway("rules")
    hybrid_like.detector = "hybrid"  # only what the service reads to choose the floor; no model is loaded
    client, up2, _ = make(gateway=hybrid_like)
    r = chat(client, messages)  # 300 texts x 200 characters is over the default 50,000
    assert r.status_code == 413 and code(r) == "too_large" and str(MIN_TEXT_CHARS) in r.json()["error"]["message"]
    assert up2.requests == []
    assert chat(client, messages[:200]).status_code == 200

    # tool arguments: one run for all the strings, and at most a few single looks
    many = json.dumps([f"w{i}" for i in range(2000)])
    call = {"id": "call_1", "type": "function", "function": {"name": "f", "arguments": many}}
    assert chat(client, [*user(), {"role": "assistant", "content": None, "tool_calls": [call]}]).status_code == 200
    assert server._argument_runs(many) == 1 + server.ARGUMENT_SINGLES
    assert server._argument_runs('{"n": 1}') == 1 and server._argument_runs('{"a": "x"}') == 1
    assert server._argument_runs("not json") == 1


# ---------------------------------------------------------------- bodies that cannot be written again
@pytest.mark.parametrize(
    "raw",
    [
        '{"model": "m", "messages": [{"role": "user", "content": "hi"}], "temperature": NaN}',
        '{"model": "m", "messages": [{"role": "user", "content": "hi"}], "top_p": Infinity}',
        '{"model": "m", "messages": [{"role": "user", "content": "hi \\ud800 there"}]}',
    ],
)
def test_a_body_that_is_not_strict_json_text_is_a_client_error(raw: str) -> None:
    client, up, _ = make()
    r = client.post("/v1/chat/completions", headers={**KEY, "Content-Type": "application/json"}, content=raw.encode())
    assert r.status_code == 400 and code(r) == "bad_request" and up.requests == []


def test_a_lone_surrogate_in_redact_is_a_client_error_and_a_real_pair_is_fine() -> None:
    client, _, _ = make()
    headers = {**KEY, "Content-Type": "application/json"}
    bad = client.post("/v1/redact", headers=headers, content=b'{"text": "mail \\ud800a@b.example now"}')
    assert bad.status_code == 400 and code(bad) == "bad_request"
    good = client.post("/v1/redact", headers=headers, content=b'{"text": "mail \\ud83d\\ude00 a@b.example now"}')
    assert good.status_code == 200 and good.json()["text"] == "mail \U0001f600 [EMAIL_1] now"


# ---------------------------------------------------------------- caller keys
def test_a_template_value_is_not_accepted_as_a_key() -> None:
    for key in ("replace-with-a-long-random-key", "changeme-changeme-changeme", "<your key>", "REPLACE_ME_REPLACE_ME"):
        with pytest.raises(ConfigError, match="placeholder"):
            Settings(api_keys=(key,)).check()
    with pytest.raises(ConfigError, match="PG_UPSTREAM_API_KEY"):
        Settings(api_keys=(CALLER_KEY,), upstream_api_key="replace-with-the-upstream-key").check()
    Settings(api_keys=(CALLER_KEY,), upstream_api_key="made-up-upstream-key").check()


def test_a_short_key_from_the_environment_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PG_NO_AUTH", "PG_API_KEYS", "PG_API_KEYS_FILE", "PG_UPSTREAM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PG_DETECTOR", "rules")
    for key in ("k1", "short-key", "fifteen-chars-x"):
        monkeypatch.setenv("PG_API_KEYS", key)
        with pytest.raises(ConfigError, match="16 characters") as e:
            Settings.from_env()
        assert key not in str(e.value)
    monkeypatch.setenv("PG_API_KEYS", "sixteen-chars-xy")
    assert Settings.from_env().api_keys == ("sixteen-chars-xy",)


def _env_file(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.strip()
    return values


def test_the_deployment_templates_do_not_start_unedited(monkeypatch: pytest.MonkeyPatch) -> None:
    """A copy of env.example that nobody filled in must not run with a key printed in the repository."""
    template = _env_file(ROOT / "deploy" / "component" / "env.example")
    assert template["PG_API_KEYS"] == ""
    for name in ("PG_NO_AUTH", "PG_API_KEYS_FILE", "PG_UPSTREAM_API_KEY", "PG_UPSTREAM_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in template.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match="PG_API_KEYS"):
        Settings.from_env()
    for name in ("env.example", "kubernetes.yaml", "docker-compose.yml", "docker-compose.full.yml"):
        text = (ROOT / "deploy" / "component" / name).read_text(encoding="utf-8")
        assert "replace-with" not in text, name
    assert "kind: Secret" not in (ROOT / "deploy" / "component" / "kubernetes.yaml").read_text(encoding="utf-8")


def test_the_owner_name_in_the_log_is_not_a_hash_of_the_key(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    plain = hashlib.sha256(CALLER_KEY.encode()).hexdigest()
    client, _, _ = make()
    with caplog.at_level(logging.INFO, logger="privacy_gateway"):
        r = client.post("/v1/redact", headers=KEY, json={"text": f"PAN {PAN}"})
    assert r.status_code == 200 and "redacted request_id=" in caplog.text
    assert plain[:12] not in caplog.text and plain[:8] not in caplog.text

    # in memory the name is new for every process; with a file vault it is tied to the vault key
    other, _, _ = make()
    assert (
        other.post("/v1/restore", headers=KEY, json={"request_id": r.json()["request_id"], "text": "x"}).status_code
        == 404
    )
    key = bytes(range(32))
    path = tmp_path / "vault.db"
    first, _, gw1 = make(gateway=Gateway("rules", vault_path=path, vault_key=key))
    rid = first.post("/v1/redact", headers=KEY, json={"text": f"PAN {PAN}"}).json()["request_id"]
    gw1.close()
    again, _, gw2 = make(gateway=Gateway("rules", vault_path=path, vault_key=key))
    restored = again.post("/v1/restore", headers=KEY, json={"request_id": rid, "text": "[PAN_1]"})
    assert restored.status_code == 200 and restored.json()["text"] == PAN  # the map is found after a restart
    gw2.close()
