"""Placeholder safety across a whole conversation, and restore results that can be trusted.

Covers privacy_gateway/engine/tokenise.py and the Gateway methods built on it. Every value is made up.
"""

from __future__ import annotations

import time

import pytest

from privacy_gateway import Gateway, RestoreIncomplete
from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Source, Span
from privacy_gateway.engine.tokenise import TOLERANT_RE, Scope, redact, restore

EMAIL = "priya.nair@example.com"
OTHER = "asha.rao@example.com"


def _span(text: str, value: str, etype: EntityType, start: int | None = None) -> Span:
    i = text.index(value) if start is None else start
    return Span(start=i, end=i + len(value), type=etype, text=value, source=Source.RULE, score=1.0, lang=Lang.EN)


# ---------------------------------------------------------------- literal tokens across texts
def test_a_literal_token_first_and_a_real_value_later_do_not_share_a_number() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    first = conv.mask("Template: Dear [EMAIL_1], thank you.")
    second = conv.mask(f"My address is {EMAIL}.")
    assert first == "Template: Dear [EMAIL_1], thank you."
    assert second == "My address is [EMAIL_2]."  # 1 is reserved for the whole conversation
    request_id = conv.commit()
    back = gw.restore(request_id, "Sent to [EMAIL_2]; the template says [EMAIL_1].")
    assert back.text == f"Sent to {EMAIL}; the template says [EMAIL_1]."
    assert back.invented == ["[EMAIL_1]"] and not back.complete


def test_a_real_value_first_and_a_literal_token_later_do_not_share_a_number() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    first = conv.mask(f"My address is {EMAIL}.")
    second = conv.mask(f"Keep the text [EMAIL_1] in the template. Copy {OTHER}.")
    assert first == "My address is [EMAIL_1]."
    # The typed token cannot stay: the LLM would see one token for two things. It gets its own.
    assert second == "Keep the text [EMAIL_3] in the template. Copy [EMAIL_2]."
    request_id = conv.commit()
    back = gw.restore(request_id, "[EMAIL_1] / [EMAIL_2] / [EMAIL_3]")
    assert back.text == f"{EMAIL} / {OTHER} / [EMAIL_1]"
    assert EMAIL not in gw.restore(request_id, second).text.split("Copy")[0]


def test_a_literal_token_clash_in_chat_restores_the_literal() -> None:
    seen: list[str] = []

    def echo(messages: list[dict[str, object]]) -> str:
        seen.append(str(messages[1]["content"]))
        return seen[0]

    messages = [
        {"role": "user", "content": f"I am at {EMAIL}."},
        {"role": "user", "content": "Reply with exactly: [EMAIL_1] is a placeholder."},
    ]
    reply = Gateway("rules").chat(messages, echo)
    assert "[EMAIL_1]" not in seen[0]
    assert reply.text == "Reply with exactly: [EMAIL_1] is a placeholder."


def test_single_text_behaviour_is_unchanged() -> None:
    text = "Please forward this to [NAME_1]. I am Rajesh Kumar."
    red = redact(text, [_span(text, "Rajesh Kumar", EntityType.NAME)])
    assert red.redacted_text == "Please forward this to [NAME_1]. I am [NAME_2]."
    assert red.mapping == {"[NAME_2]": "Rajesh Kumar"} and red.span_tokens == ["[NAME_2]"]
    assert red.scan_text == red.redacted_text


def test_reserved_numbers_live_on_the_scope() -> None:
    scope = Scope()
    redact("See NAME_2 and [NAME_1].", [], scope)
    assert scope.reserved == {"NAME": {1, 2}}
    text = "From Rajesh Kumar."
    assert redact(text, [_span(text, "Rajesh Kumar", EntityType.NAME)], scope).span_tokens == ["[NAME_3]"]


# ---------------------------------------------------------------- overlapping spans
def test_overlapping_spans_do_not_duplicate_or_drop_characters() -> None:
    text = "Contact Rajesh Kumar Sharma today."
    spans = [
        _span(text, "Rajesh Kumar", EntityType.NAME),
        _span(text, "Kumar Sharma", EntityType.NAME),
        _span(text, "Kumar", EntityType.NAME),
    ]
    red = redact(text, spans)
    assert red.redacted_text == "Contact [NAME_1] today."
    assert red.mapping == {"[NAME_1]": "Rajesh Kumar Sharma"}
    assert red.span_tokens == ["[NAME_1]"] * 3  # still one placeholder per span given
    assert restore(red.redacted_text, red.mapping).restored_text == text


def test_blank_ranges_only_change_the_scan_text() -> None:
    text = "Write to help@bank.example about ABCPN1234F."
    red = redact(text, [_span(text, "ABCPN1234F", EntityType.PAN)], blank=[(9, 26)])
    assert red.redacted_text == "Write to help@bank.example about [PAN_1]."
    assert red.scan_text == "Write to " + " " * 17 + " about [PAN_1]."


def test_many_spans_and_literal_tokens_stay_fast() -> None:
    parts, spans, pos = [], [], 0
    for i in range(2000):
        value = f"user{i}@example.com"
        chunk = f"[NAME_{i % 900 + 1}] wrote from "
        parts.append(chunk + value + ". ")
        start = pos + len(chunk)
        spans.append(
            Span(
                start=start,
                end=start + len(value),
                type=EntityType.EMAIL,
                text=value,
                source=Source.RULE,
                score=1.0,
                lang=Lang.EN,
            )
        )
        pos += len(chunk) + len(value) + 2
    text = "".join(parts)
    t0 = time.perf_counter()
    red = redact(text, spans)
    took = time.perf_counter() - t0
    assert took < 2.0, f"redact took {took:.2f} s"
    assert len(red.mapping) == 2000 and "@example.com" not in red.redacted_text
    assert red.redacted_text.count("[NAME_") == 2000  # every typed token is still there


# ---------------------------------------------------------------- restore results
def test_markdown_escaped_placeholders_restore() -> None:
    mapping = {"[NAME_1]": "Rajesh Kumar", "[CLAIM_1]": "CLM-2025-004817"}
    r = restore(r"Dear \[NAME\_1\], about [CLAIM\_1] and \[CLAIM_1\] and CLAIM\_1.", mapping)
    assert r.restored_text == "Dear Rajesh Kumar, about CLM-2025-004817 and CLM-2025-004817 and CLM-2025-004817."
    assert r.leftover == [] and r.invented == []
    assert TOLERANT_RE.fullmatch(r"\[NAME\_1\]") and TOLERANT_RE.fullmatch("[NAME_1]")
    # Prose is still left alone.
    assert restore("about claim 1 of 2", mapping).restored_text == "about claim 1 of 2"


@pytest.mark.parametrize(
    ("reply", "leftover"),
    [
        ("Dear [NAME_1", ["[NAME_1"]),
        ("Dear [NAME_1 and more", ["[NAME_1"]),
        ("Dear NAME_1] and more", ["NAME_1]"]),
        ("Dear [NAME_", ["[NAME_"]),
        ("We wrote to [NA", ["[NA"]),
    ],
)
def test_half_a_placeholder_is_reported(reply: str, leftover: list[str]) -> None:
    gw = Gateway("rules")
    request_id = gw.vault.put({"[NAME_1]": "Rajesh Kumar"})
    result = gw.restore(request_id, reply)
    assert result.leftover == leftover and not result.complete
    with pytest.raises(RestoreIncomplete) as e:
        gw.restore(request_id, reply, strict=True)
    assert e.value.leftover == leftover and "Rajesh" not in str(e.value)


def test_complete_restores_and_ordinary_brackets_are_complete() -> None:
    gw = Gateway("rules")
    request_id = gw.vault.put({"[NAME_1]": "Rajesh Kumar", "[PAN_1]": "ABCPN1234F"})
    ok = gw.restore(request_id, "Dear [NAME_1] (see [note 4] and list [a, b]).", strict=True)
    assert ok.complete and ok.text == "Dear Rajesh Kumar (see [note 4] and list [a, b])."
    assert ok.unrestored == ["[PAN_1]"]  # not mentioned by the LLM: normal, still complete
    for reply in ("Dear [NAME_9].", "Dear [NAME].", "Ref [ORDER_2]."):
        assert not gw.restore(request_id, reply).complete
        with pytest.raises(RestoreIncomplete):
            gw.restore(request_id, reply, strict=True)


def test_chat_reply_reports_completeness() -> None:
    gw = Gateway("rules")
    messages = [{"role": "user", "content": "PAN ABCPN1234F"}]
    assert gw.chat(messages, lambda m: "Got [PAN_1].").complete
    cut = gw.chat(messages, lambda m: "Got [PAN_1] and [PAN_")
    assert not cut.complete and cut.restored.leftover == ["[PAN_"]


# ---------------------------------------------------------------- values the detector misses later on
def test_a_value_already_masked_is_masked_wherever_it_comes_back() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    assert conv.mask(f"Mr. Rajesh Kumar wrote from {EMAIL}.") == "Mr. [NAME_1] wrote from [EMAIL_1]."
    # The rules find no name without a title; the conversation already knows this one.
    later = conv.mask("I will ask Rajesh today; kumar's file is with RAJESH KUMAR.")
    assert later == "I will ask [NAME_1] today; kumar's file is with [NAME_1]."
    assert conv.counts["REPEAT"] == 2
    off = gw.conversation()
    off.remask_known = False
    off.mask("Mr. Rajesh Kumar wrote.")
    assert off.mask("Ask Rajesh.") == "Ask Rajesh."


def test_a_name_part_shared_by_two_people_is_left_alone() -> None:
    conv = Gateway("rules").conversation()
    conv.mask("Mr. Rajesh Kumar and Mr. Anil Kumar wrote.")
    assert conv.mask("Kumar called; Anil did not.") == "Kumar called; [NAME_2] did not."
