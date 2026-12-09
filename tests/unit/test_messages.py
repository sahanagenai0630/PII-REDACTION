"""Chat messages are rebuilt from fields that can be checked (privacy_gateway/messages.py).

The leak these tests pin down: tool-call arguments, names and unknown fields used to be copied to the
LLM as they were. Everything runs on the rules detector. Every value is made up.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from privacy_gateway import EgressBlocked, Gateway, UnknownRequest, UnsupportedMessage
from privacy_gateway.messages import (
    MESSAGE_KEYS,
    guard_payload,
    mask_json_text,
    mask_message,
    restore_json_text,
)

PAN = "ABCPN1234F"
EMAIL = "priya.nair@example.com"
OTHER_EMAIL = "asha.rao@example.com"
SSN = "123-45-6789"
CARD = 4539148803436467
PRIVATE = (PAN, EMAIL, OTHER_EMAIL, SSN, str(CARD), "priya.nair", "asha.rao")


class Recorder:
    """Stands in for the LLM: keeps what it was sent and answers with a fixed text."""

    def __init__(self, reply: Any = "ok") -> None:
        self.calls: list[list[dict[str, Any]]] = []
        self.reply = reply

    def __call__(self, messages: list[dict[str, Any]]) -> Any:
        self.calls.append(messages)
        return self.reply


def _tool_call(arguments: Any, **extra: Any) -> dict[str, Any]:
    call = {"id": "call_a1", "type": "function", "function": {"name": "update_record", "arguments": arguments}}
    return {"role": "assistant", "content": None, "tool_calls": [{**call, **extra}]}


def _never(messages: list[dict[str, Any]]) -> str:
    pytest.fail("the LLM was called")


# ---------------------------------------------------------------- the leak
def test_tool_call_arguments_never_reach_the_llm_unmasked() -> None:
    arguments = json.dumps(
        {
            "pan": PAN,
            "contact": {"email": EMAIL, "note": f"SSN {SSN} on file"},
            OTHER_EMAIL: "primary",  # a private value used as a key
            "card": CARD,  # a bare number
            "tags": ["vip", EMAIL],
            "retries": 3,
            "active": True,
        }
    )
    llm = Recorder("Updated [PAN_1].")
    messages = [
        {"role": "user", "content": "Please update my record."},
        _tool_call(arguments),
        {"role": "tool", "tool_call_id": "call_a1", "name": "update_record", "content": f"stored {EMAIL}"},
    ]
    reply = Gateway("rules").chat(messages, llm)

    wire = json.dumps(llm.calls[0], ensure_ascii=False)
    for value in PRIVATE:
        assert value not in wire
    sent_args = json.loads(llm.calls[0][1]["tool_calls"][0]["function"]["arguments"])
    assert sent_args["pan"] == "[PAN_1]" and sent_args["retries"] == 3 and sent_args["active"] is True
    assert isinstance(sent_args["card"], str) and sent_args["card"].startswith("[CARD_")
    assert not any("@" in key for key in sent_args)
    assert reply.text == f"Updated {PAN}."
    assert json.loads(messages[1]["tool_calls"][0]["function"]["arguments"])["pan"] == PAN  # caller's copy untouched


def test_legacy_function_call_refusal_and_reasoning_are_masked() -> None:
    llm = Recorder()
    messages = [
        {"role": "user", "content": "hello"},
        {
            "role": "assistant",
            "content": "",
            "function_call": {"name": "lookup", "arguments": json.dumps({"email": EMAIL})},
            "refusal": f"I cannot share {PAN}.",
            "reasoning_content": f"The customer wrote from {EMAIL}.",
        },
    ]
    Gateway("rules").chat(messages, llm)
    wire = json.dumps(llm.calls[0])
    assert EMAIL not in wire and PAN not in wire
    assert llm.calls[0][1]["function_call"] == {"name": "lookup", "arguments": '{"email": "[EMAIL_1]"}'}


def test_arguments_that_are_not_json_are_masked_as_plain_text() -> None:
    llm = Recorder()
    Gateway("rules").chat([_tool_call(f"{{broken json, email {EMAIL}")], llm)
    assert llm.calls[0][0]["tool_calls"][0]["function"]["arguments"] == "{broken json, email [EMAIL_1]"


def test_a_message_is_rebuilt_not_copied() -> None:
    conv = Gateway("rules").conversation()
    part = {"type": "text", "text": f"PAN {PAN}", "cache_control": {"type": "ephemeral"}}
    call = {"id": "call_a1", "type": "function", "index": 0, "function": {"name": "f", "arguments": "{}", "x": 1}}
    out = mask_message(conv, {"role": "assistant", "content": [part], "tool_calls": [call]})
    assert out == {
        "role": "assistant",
        "content": [{"type": "text", "text": "PAN [PAN_1]"}],
        "tool_calls": [{"id": "call_a1", "type": "function", "function": {"name": "f", "arguments": "{}"}}],
    }
    assert set(out) <= set(MESSAGE_KEYS)


# ---------------------------------------------------------------- what cannot be checked is refused
@pytest.mark.parametrize(
    "message",
    [
        {"role": "user", "content": "hi", "metadata": {"customer": EMAIL}},  # unknown key
        {"role": "user", "content": [{"type": "input_audio", "input_audio": {"data": "AAAA", "format": "wav"}}]},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "user", "content": [{"type": "file", "file": {"file_id": "file-1"}}]},
        {"role": "assistant", "function_call": {"name": "lookup", "arguments": {"email": EMAIL}}},  # object
        _tool_call({"email": EMAIL}),  # object arguments in a tool call
        {"role": "user", "name": EMAIL, "content": "hi"},  # an email where a name belongs
        {"role": "user", "name": PAN, "content": "hi"},  # a well-formed identifier that is a PAN
        {"role": "tool", "tool_call_id": f"call {SSN}", "content": "done"},
        _tool_call("{}", id=f"id-{EMAIL}"),
        {"role": "assistant", "tool_calls": [{"type": "function", "function": {"name": EMAIL, "arguments": "{}"}}]},
        {"role": "assistant", "tool_calls": [{"type": "custom", "custom": {"name": "f", "input": EMAIL}}]},
        {"role": 7, "content": "hi"},
        {"content": "hi"},
        {"role": "user", "content": 42},
    ],
)
def test_messages_that_cannot_be_checked_are_refused_before_the_llm(message: dict[str, Any]) -> None:
    gw = Gateway("rules")
    with pytest.raises(UnsupportedMessage) as e:
        gw.chat([{"role": "user", "content": "hello"}, message], _never)
    assert e.value.code in ("bad_request", "unsupported_content")
    assert isinstance(e.value, TypeError)
    for value in PRIVATE:
        assert value not in str(e.value)  # the error names the rule, never the content
    assert len(gw.vault) == 0  # type: ignore[arg-type]


def test_the_whole_payload_is_checked_after_masking(monkeypatch: pytest.MonkeyPatch) -> None:
    # If a masking step ever let an ID through, the payload check is the net under it.
    from privacy_gateway import gateway as gateway_module

    def leaky(conv: Any, message: dict[str, Any], *, system_messages: str = "rules") -> dict[str, Any]:
        return dict(message)

    monkeypatch.setattr(gateway_module, "mask_message", leaky)
    gw = Gateway("rules")
    message = {"role": "user", "content": "hello", "metadata": {"reply_to": EMAIL}}
    with pytest.raises(EgressBlocked):
        gw.chat([message], _never)
    assert len(gw.vault) == 0  # type: ignore[arg-type]
    with pytest.raises(EgressBlocked):
        guard_payload(gw, {"tools": [{"function": {"description": f"e.g. {EMAIL}"}}]})


# ---------------------------------------------------------------- JSON in, valid JSON out
def test_mask_json_text_keeps_the_shape_and_shares_the_numbering() -> None:
    conv = Gateway("rules").conversation()
    first = json.loads(mask_json_text(conv, json.dumps({"a": EMAIL, "n": 12, "f": 1.5, "none": None, "l": [PAN]})))
    assert first == {"a": "[EMAIL_1]", "n": 12, "f": 1.5, "none": None, "l": ["[PAN_1]"]}
    assert json.loads(mask_json_text(conv, json.dumps({"again": EMAIL}))) == {"again": "[EMAIL_1]"}
    assert mask_json_text(conv, "") == ""


def test_restore_json_text_stays_valid_json_when_the_value_has_a_quote_and_a_backslash() -> None:
    gw = Gateway("rules")
    awkward = 'ACME "North" \\ Unit 7'  # a made-up address line with a double quote and a backslash
    request_id = gw.vault.put({"[ADDRESS_1]": awkward, "[EMAIL_1]": EMAIL})
    raw = json.dumps({"address": "[ADDRESS_1]", "[EMAIL_1]": ["to [ADDRESS_1]", 3], "ok": True})
    restored = restore_json_text(gw, request_id, raw)
    assert json.loads(restored) == {"address": awkward, EMAIL: [f"to {awkward}", 3], "ok": True}
    assert gw.restore_json(request_id, raw) == restored
    assert gw.restore_json(request_id, "not json, [EMAIL_1]") == f"not json, {EMAIL}"
    with pytest.raises(UnknownRequest):
        restore_json_text(gw, "never-issued", raw)


def test_masked_arguments_round_trip_through_restore_json() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    original = {"email": EMAIL, OTHER_EMAIL: "primary", "pan": PAN}
    masked = mask_json_text(conv, json.dumps(original))
    request_id = conv.commit()
    assert json.loads(gw.restore_json(request_id, masked)) == original
