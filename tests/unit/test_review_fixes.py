"""Behaviour fixed after the review of the component: one test or more per finding.

Rules detector unless a test says otherwise, made-up values only. The tests of the HTTP service are
in tests/unit/test_server_fixes.py.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import pytest

from privacy_gateway import AsyncGateway, EntityType, Gateway, Policy, RestoreIncomplete
from privacy_gateway import gateway as gateway_module
from privacy_gateway.engine import hold, vault
from privacy_gateway.engine import model as model_module
from privacy_gateway.gateway import Conversation, EgressBlocked
from privacy_gateway.messages import (
    ARGUMENT_SINGLES,
    UnsupportedMessage,
    guard_payload,
    mask_json_text,
    mask_message,
)

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
needs_pack = pytest.mark.skipif(not (PACK / "manifest.json").is_file(), reason="model pack not built")

PAN = "ABCPN1234F"
CARD = "4111 1111 1111 1111"


def _tool_call(call_id: str, arguments: str = "{}") -> dict[str, Any]:
    call = {"id": call_id, "type": "function", "function": {"name": "lookup", "arguments": arguments}}
    return {"role": "assistant", "content": None, "tool_calls": [call]}


# ---------------------------------------------------------------- ids the LLM issued
def test_random_tool_call_ids_are_never_refused() -> None:
    """A UUID or hex id often has six or ten digits in a row. That is not a postcode or a phone number."""
    gw = Gateway("rules")
    rng = random.Random(20261208)
    ids: list[str] = []
    for _ in range(2000):
        u = uuid.UUID(int=rng.getrandbits(128), version=4)
        ids += [str(u), u.hex, f"chatcmpl-tool-{u.hex}", f"chatcmpl-tool-{u}", f"call_{u.hex[:24]}"]
    for call_id in ids:
        conv = gw.conversation()
        sent = [mask_message(conv, _tool_call(call_id)), mask_message(conv, {"role": "tool", "tool_call_id": call_id})]
        assert sent[0]["tool_calls"][0]["id"] == call_id and sent[1]["tool_call_id"] == call_id
        guard_payload(gw, sent)


def test_a_tool_call_id_that_is_an_id_number_is_still_refused() -> None:
    gw = Gateway("rules")
    for call_id in (PAN, "call_4111111111111111", "priya.nair@example.com"):
        with pytest.raises(UnsupportedMessage) as e:
            mask_message(gw.conversation(), {"role": "tool", "tool_call_id": call_id, "content": "ok"})
        assert call_id not in str(e.value)
    with pytest.raises(EgressBlocked):
        guard_payload(gw, [{"role": "tool", "tool_call_id": PAN, "content": "ok"}])


# ---------------------------------------------------------------- fields a provider adds
def test_empty_provider_fields_are_left_out_and_full_ones_are_refused() -> None:
    gw = Gateway("rules")
    message = {
        "role": "assistant",
        "content": f"Your PAN {PAN} is on file.",
        "refusal": None,
        "annotations": [],
        "audio": None,
        "function_call": None,
        "tool_calls": None,
        "reasoning": f"The customer gave PAN {PAN}.",
    }
    sent = mask_message(gw.conversation(), message)
    assert "annotations" not in sent and "audio" not in sent
    assert sent["content"] == "Your PAN [PAN_1] is on file." and sent["reasoning"] == "The customer gave PAN [PAN_1]."
    for extra in ({"annotations": [{"type": "url_citation"}]}, {"audio": {"id": "a1"}}, {"note": "x"}):
        with pytest.raises(UnsupportedMessage):
            mask_message(gw.conversation(), {"role": "assistant", "content": "hello", **extra})


# ---------------------------------------------------------------- cost of a long conversation
def test_two_thousand_short_messages_are_masked_in_seconds() -> None:
    """Each message adds a value. The known-value step must not redo its work for every one of them."""
    gw = Gateway("rules")
    conv = gw.conversation()
    started = time.perf_counter()
    sent = [mask_message(conv, {"role": "user", "content": f"u{i}@b.example"}) for i in range(2000)]
    arguments = json.dumps([f"v{i}@b.example" for i in range(3000)])
    mask_message(conv, _tool_call("call_1", arguments))
    assert time.perf_counter() - started < 20  # measured: under 2 s; it was 31 s and 78 s before
    assert sent[0]["content"] == "[EMAIL_1]" and sent[-1]["content"] == "[EMAIL_2000]"
    # the step still does its job: a value masked earlier is masked where no detector would find it
    assert conv.mask("see U7@B.EXAMPLE") == "see [EMAIL_8]"


class _CountingDetector:
    """Stands in for `detect`: records every text it is given and finds nothing."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def __call__(self, text: str, system: str, lang: str, **_: Any) -> tuple[list[Any], list[Any]]:
        if system != "A":
            self.texts.append(text)
        return [], []


def test_tool_arguments_cost_one_model_run_plus_a_few_single_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    gw = Gateway("rules")
    gw.system = "C"  # behave like the hybrid detector, with the stand-in below as the model
    seen = _CountingDetector()
    monkeypatch.setattr(gateway_module, "detect", seen)
    values = {f"field_{i}": word for i, word in enumerate(["refund", "open", "high"] * 200)}
    out = mask_json_text(gw.conversation(), json.dumps({"customerName": "Rajesh Kumar", **values}))
    assert json.loads(out)["customerName"] == "Rajesh Kumar"  # the stand-in finds nothing
    assert len(seen.texts) == 1 + ARGUMENT_SINGLES  # not 601
    # every value is read with its key in front of it, the way a form is written
    assert "customer Name: Rajesh Kumar" in seen.texts[0] and "field 3: refund" in seen.texts[0]
    assert seen.texts[1:] == ["Rajesh Kumar", "refund", "open", "high"]

    seen.texts.clear()
    mask_json_text(gw.conversation(), json.dumps({"note": "Order 7 arrived late, please call me back today."}))
    assert len(seen.texts) == 1  # a sentence carries its own context: no second look


def test_values_in_tool_arguments_keep_their_own_placeholders_when_masked_together() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    raw = json.dumps({"to": "a.nair@example.com", "cc": ["b.rao@example.com", "x"], "n": 3, "pan": PAN, "": ""})
    out = json.loads(mask_json_text(conv, raw))
    assert out == {"to": "[EMAIL_1]", "cc": ["[EMAIL_2]", "x"], "n": 3, "pan": "[PAN_1]", "": ""}
    # two short values next to each other are not read as one number
    assert conv.mask_many(["4111 1111", "1111 1111"]) == ["4111 1111", "1111 1111"]


@needs_pack
def test_a_bare_name_in_tool_arguments_is_masked_by_the_name_model() -> None:
    """With the real model, in its own process: the joint run must not lose a name a single run finds."""
    script = (
        "import json\n"
        "from privacy_gateway import Gateway\n"
        "from privacy_gateway.messages import mask_json_text\n"
        "gw = Gateway()\n"
        "args = [\n"
        "    {'to': 'Eleanor Whitfield', 'city': 'Leeds', 'note': 'Call Priya Nair on 07700 900123', 'tags': ['a']},\n"
        "    {'team': 'billing', 'q': 'Whitfield', 'lang': 'en', 'assignee': 'Vikram Singh', 'unit': 'kg'},\n"
        "    {'first_name': 'Jean', 'last_name': 'Dupont', 'status': 'open'},\n"
        "]\n"
        "print(json.dumps([json.loads(mask_json_text(gw.conversation(), json.dumps(a))) for a in args]))\n"
    )
    env = {**os.environ, "PII_MODEL_PACK": str(PACK), "HF_HUB_OFFLINE": "1"}
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, env=env, cwd=ROOT, timeout=300
    )
    assert done.returncode == 0, done.stderr[-2000:]
    first, second, third = json.loads(done.stdout.strip().splitlines()[-1])
    assert first["to"].startswith("[NAME_") and "Priya" not in first["note"] and "07700" not in first["note"]
    assert second["q"].startswith("[NAME_") and second["assignee"].startswith("[NAME_")
    assert third["first_name"].startswith("[NAME_") and third["last_name"].startswith("[NAME_")
    assert (first["city"], second["team"], second["unit"], third["status"]) == ("Leeds", "billing", "kg", "open")


# ---------------------------------------------------------------- policy: a deny entry is masked whole
@pytest.mark.parametrize(
    ("deny", "text", "expected"),
    [
        (re.compile(r"PRJ-[A-Z]{4}-\d{10}"), "Status of PRJ-ABCD-9876543210 please.", "Status of [CLAIM_1] please."),
        ("Project Falcon 9876543210", "Status of Project Falcon 9876543210 please.", "Status of [CLAIM_1] please."),
        (
            "Acme Internal priya.nair@example.com",
            "From Acme Internal priya.nair@example.com today",
            "From [CLAIM_1] today",
        ),
    ],
)
def test_a_deny_value_that_contains_a_detected_detail_is_masked_whole(
    deny: str | re.Pattern[str], text: str, expected: str
) -> None:
    gw = Gateway("rules", policy=Policy(deny=((deny, EntityType.CLAIM_NO),)))
    r = gw.redact(text)
    assert r.text == expected
    assert gw.restore(r.request_id, r.text).text == text


# ---------------------------------------------------------------- remasking known values
def test_a_capital_at_the_start_of_a_sentence_is_not_taken_for_a_name() -> None:
    gw = Gateway("rules")
    sent: list[dict[str, Any]] = []

    def llm(messages: list[dict[str, Any]]) -> str:
        sent.extend(messages)
        return "ok"

    first = f"Dear Mark Stone, your PAN {PAN} is on file."
    second = "Mark this ticket as urgent. Will you do it? Stone walls are nice.\nMark it today: Stone said so."
    gw.chat([{"role": "user", "content": first}, {"role": "user", "content": second}], llm)
    assert sent[0]["content"] == "Dear [NAME_1], your PAN [PAN_1] is on file."
    # "Mark" and "Stone" open a sentence or a line four times: left alone. "Stone said" follows a colon.
    assert sent[1]["content"] == second

    sent.clear()
    inside = "I told Mark about it, and then Stone called."
    gw.chat([{"role": "user", "content": first}, {"role": "user", "content": inside}], llm)
    # inside a sentence a capital is a sign of a name
    assert sent[1]["content"] == "I told [NAME_1] about it, and then [NAME_1] called."

    sent.clear()
    gw.chat(
        [{"role": "user", "content": first}, {"role": "user", "content": "I told Mark about it."}],
        llm,
        remask_known=False,
    )
    assert sent[1]["content"] == "I told Mark about it."  # the switch: only what the detector finds


# ---------------------------------------------------------------- participant names
def test_role_words_as_participant_names_do_not_reach_the_name_model(monkeypatch: pytest.MonkeyPatch) -> None:
    gw = Gateway("rules")
    asked: list[str] = []
    real = Conversation.finds

    def finds(self: Conversation, text: str, *, rules_only: bool = True) -> bool:
        if not rules_only:
            asked.append(text)
            return True  # the name model would object: it takes some role words for a person
        return real(self, text, rules_only=rules_only)

    monkeypatch.setattr(Conversation, "finds", finds)
    for name in ("supervisor", "researcher", "user_proxy", "code_executor", "agent_7", "Web-Surfer", "planner.2"):
        sent = mask_message(gw.conversation(), {"role": "user", "name": name, "content": "hello"})
        assert sent["name"] == name
    assert asked == []
    with pytest.raises(UnsupportedMessage, match="Policy.allow"):
        mask_message(gw.conversation(), {"role": "user", "name": "alice", "content": "hello"})
    assert asked == ["alice"]
    # a function name is never shown to the name model
    assert mask_message(gw.conversation(), {"role": "tool", "name": "alice_lookup", "content": "ok"})["name"]
    assert asked == ["alice"]


# ---------------------------------------------------------------- vault lifetime
@pytest.mark.parametrize("name", ["PG_VAULT_TTL_SECONDS", "VAULT_TTL_SECONDS"])
@pytest.mark.parametrize("value", ["0", "-5"])
def test_a_vault_lifetime_below_one_second_is_refused(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    for other in ("PG_VAULT_TTL_SECONDS", "VAULT_TTL_SECONDS"):
        monkeypatch.delenv(other, raising=False)
    monkeypatch.setenv(name, value)
    with pytest.raises(vault.VaultConfigError, match=name):
        vault.default_ttl()
    with pytest.raises(vault.VaultConfigError, match=name):
        Gateway("rules")


# ---------------------------------------------------------------- asyncio wrapper
def test_the_async_gateway_takes_the_same_options_as_the_gateway() -> None:
    async def run() -> None:
        agw = AsyncGateway(Gateway("rules"))
        r = await agw.redact(f"PAN {PAN}")
        with pytest.raises(RestoreIncomplete):
            await agw.restore(r.request_id, "[PAN_1] and [NAME_7]", strict=True)
        assert (await agw.restore(r.request_id, "[PAN_1]", strict=True)).text == PAN
        held = await agw.redact("Order 20261208123 is late.")
        assert held.held
        await agw.guard(held, allow_held=True)
        await agw.guard(held, allow_held={"long_digit_run"})

    asyncio.run(run())


# ---------------------------------------------------------------- model pack choice
def test_a_pack_that_cannot_be_used_does_not_stay_chosen(tmp_path: Path) -> None:
    before = model_module.pack_override()
    with pytest.raises(model_module.ModelUnavailable, match="cannot be used"):
        Gateway(model_pack=tmp_path / "no-such-pack")
    assert model_module.pack_override() == before


def _pack_folder(folder: Path) -> Path:
    """A folder that passes the start-up check: a manifest and two files of the stated size."""
    folder.mkdir()
    (folder / "model.onnx").write_bytes(b"not a model")
    (folder / "tokenizer.json").write_text("{}", encoding="utf-8")
    files = {
        name: {"sha256": "0" * 64, "bytes": (folder / name).stat().st_size} for name in ("model.onnx", "tokenizer.json")
    }
    manifest = {"format": "privacy-gateway-model-pack/1", "name": "test-model", "version": "0.0.1", "model": {}}
    (folder / "manifest.json").write_text(json.dumps({**manifest, "files": files}), encoding="utf-8")
    return folder


def test_a_pack_without_the_ner_extra_is_reported_at_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Core install plus `pack install`: the Gateway must say what is missing, not fail on the first text."""
    before = model_module.pack_override()
    real = importlib.util.find_spec

    def find_spec(name: str, *args: Any, **kwargs: Any) -> Any:
        return None if name in ("numpy", "onnxruntime", "tokenizers") else real(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(model_module, "BACKEND", "auto")
    with pytest.raises(model_module.ModelUnavailable) as e:
        Gateway(model_pack=_pack_folder(tmp_path / "pack"))
    assert "[ner]" in str(e.value) and "onnxruntime" in str(e.value)
    assert model_module.pack_override() == before


# ---------------------------------------------------------------- the outgoing check over a payload
@pytest.mark.parametrize(
    "payload",
    [
        {"x": f"PAN:\n{PAN}"},
        {"x": f"Card:\t{CARD}"},
        {"stop": ["SSN:\r\n536-22-1234"]},
        {"prediction": {"content": f"Customer details\nPAN:\t{PAN}\nCard:\t{CARD}"}},
        {"tools": [{"function": {"parameters": {"default": f"Card on file:\n{CARD}"}}}]},
        {"n": 4111111111111111},
        {f"note\n{PAN}": 1},
    ],
)
def test_the_payload_check_finds_an_id_after_a_line_break_or_tab(payload: dict[str, Any]) -> None:
    with pytest.raises(EgressBlocked):
        guard_payload(Gateway("rules"), payload)


def test_the_payload_check_passes_a_clean_payload() -> None:
    guard_payload(Gateway("rules"), {"stop": ["\nUser:", "\t"], "n": 2, "tools": [{"function": {"name": "f"}}]})


# ---------------------------------------------------------------- chat profile: which prefixes are neutral
@pytest.mark.parametrize(
    "text",
    [
        "Please update Acc-50100234567891 for me",
        "My licence is DL-0420110012345, valid to 2030.",
        "emp-234567890123 joined last week",
        "Kto-1234567890 ist gesperrt",
        "MRN-48291037 was admitted",
        "CIF-10293847561 needs KYC",
        "UAN-100123456789 is linked",
        "cust-88213455 called twice",
    ],
)
def test_chat_holds_a_number_behind_a_prefix_that_is_not_on_the_neutral_list(text: str) -> None:
    assert hold.leftover_scan(text, profile="chat") != []
    assert Gateway("rules", hold_profile="chat").redact(text).held


@pytest.mark.parametrize("text", ["Order ORD-20261207 shipped.", "PO-20261207 is approved.", "See build-20261207."])
def test_chat_still_lets_order_and_build_numbers_through(text: str) -> None:
    assert hold.leftover_scan(text, profile="chat") == []
    assert hold.leftover_scan(text, profile="letters") == ["long_digit_run"]


# ---------------------------------------------------------------- one placeholder per value
def test_two_addresses_that_differ_by_a_dot_get_two_placeholders() -> None:
    gw = Gateway("rules")
    text = (
        "Send the statement to a.nair@example.com and the invoice to an.air@example.com. "
        "Also john.smith@example.com, johnsmith@example.com and John.Smith@Example.com."
    )
    r = gw.redact(text)
    assert r.text == (
        "Send the statement to [EMAIL_1] and the invoice to [EMAIL_2]. Also [EMAIL_3], [EMAIL_4] and [EMAIL_3]."
    )
    reply = "Statement: [EMAIL_1]. Invoice: [EMAIL_2]. Copy: [EMAIL_4]."
    assert gw.restore(r.request_id, reply).text == (
        "Statement: a.nair@example.com. Invoice: an.air@example.com. Copy: johnsmith@example.com."
    )


def test_a_number_written_with_other_grouping_is_still_one_value() -> None:
    r = Gateway("rules").redact(f"Card {CARD}, again 4111-1111-1111-1111, again 4111111111111111.")
    assert r.text == "Card [CARD_1], again [CARD_1], again [CARD_1]."
