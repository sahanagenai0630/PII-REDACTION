"""Policy: what to mask, what to leave visible, what to add (privacy_gateway/policy.py).

Rules detector only. Every value is made up.
"""

from __future__ import annotations

import re

import pytest

from privacy_gateway import EgressBlocked, EntityType, Gateway, Policy, Span
from privacy_gateway.contracts.span import Lang, Source

LETTER = "Please update my records. PAN ABCPN1234F, mobile +91 98765 43210, email priya.nair@example.com."
SUPPORT = "support@bank.example"
CUSTOMER = "priya.nair@example.com"


def test_an_allowed_value_stays_visible_and_everything_else_is_still_masked() -> None:
    gw = Gateway("rules", policy=Policy(allow=(SUPPORT,)))
    r = gw.redact(f"Write to {SUPPORT} or to {CUSTOMER}. Again: SUPPORT@BANK.EXAMPLE.")
    assert r.text == f"Write to {SUPPORT} or to [EMAIL_1]. Again: SUPPORT@BANK.EXAMPLE."
    assert not r.held and r.hold_reasons == []  # the visible address is not a leftover
    assert [s.text for s in r.spans] == [CUSTOMER]
    gw.guard(r)
    gw.guard(r.text)
    with pytest.raises(EgressBlocked) as e:  # an address that is not on the list still blocks
        gw.guard(f"Write to {SUPPORT} or to {CUSTOMER}.")
    assert e.value.types == ["EMAIL"]
    # Without the policy the same text has two masked addresses.
    assert Gateway("rules").redact(f"Write to {SUPPORT} or to {CUSTOMER}.").text.count("[EMAIL_") == 2


def test_an_allow_pattern_must_match_the_whole_value() -> None:
    gw = Gateway("rules", policy=Policy(allow=(re.compile(r"[a-z]+@bank\.example"),)))
    r = gw.redact(f"Write to {SUPPORT}, not to {CUSTOMER} or to x.{SUPPORT}.")
    assert SUPPORT in r.text and CUSTOMER not in r.text and r.text.count("[EMAIL_") == 2
    gw.guard(r.text)


def test_mask_chooses_the_types_and_guard_follows() -> None:
    everything_but_email = frozenset(set(EntityType) - {EntityType.EMAIL})
    gw = Gateway("rules", policy=Policy(mask=everything_but_email))
    r = gw.redact(LETTER)
    assert CUSTOMER in r.text and "ABCPN1234F" not in r.text and "98765" not in r.text
    assert not r.held
    gw.guard(r)  # the visible email does not block
    with pytest.raises(EgressBlocked) as e:  # a visible PAN still does
        gw.guard(f"PAN ABCPN1234F, email {CUSTOMER}")
    assert e.value.types == ["PAN"]

    only_pan = Gateway("rules", policy=Policy(mask=frozenset({EntityType.PAN})))
    assert only_pan.redact(LETTER).text == (
        "Please update my records. PAN [PAN_1], mobile +91 98765 43210, email priya.nair@example.com."
    )


def test_what_policy_did_not_leave_visible_is_still_held() -> None:
    gw = Gateway("rules", policy=Policy(allow=(SUPPORT,)))
    r = gw.redact(f"Write to {SUPPORT}. Order 12345678 is late.")
    assert r.held and r.leftovers == ["long_digit_run"]


def test_deny_masks_a_value_the_detectors_do_not_know() -> None:
    policy = Policy(deny=((re.compile(r"\bPRJ-[A-Z]{4}\b"), EntityType.CLAIM_NO), ("Project Kestrel", EntityType.NAME)))
    gw = Gateway("rules", policy=policy)
    r = gw.redact("Ticket PRJ-QZXV and PRJ-QZXV again, for project kestrel. PAN ABCPN1234F.")
    assert r.text == "Ticket [CLAIM_1] and [CLAIM_1] again, for [NAME_1]. PAN [PAN_1]."
    assert {s.type for s in r.spans} == {EntityType.CLAIM_NO, EntityType.NAME, EntityType.PAN}
    assert gw.restore(r.request_id, "[CLAIM_1] / [NAME_1]").text == "PRJ-QZXV / project kestrel"


def test_an_extra_detector_adds_spans_and_overlaps_are_dropped() -> None:
    def badge_numbers(text: str, lang: str) -> list[Span]:
        spans = []
        for m in re.finditer(r"badge [A-Z]\d{3}|example\.com", text):
            spans.append(
                Span(
                    start=m.start(),
                    end=m.end(),
                    type=EntityType.POLICY_NO,
                    text=m.group(0),
                    source=Source.RULE,
                    score=1.0,
                    lang=Lang(lang),
                )
            )
        return spans

    gw = Gateway("rules", policy=Policy(extra_detectors=(badge_numbers,)))
    r = gw.redact(f"She showed badge K204 and wrote from {CUSTOMER}.")
    # "example.com" overlaps the email the rules already found, so that extra span is dropped.
    assert r.text == "She showed [POLICY_1] and wrote from [EMAIL_1]."
    conv = gw.conversation()
    assert conv.mask("badge K204") == "[POLICY_1]" and conv.counts == {"POLICY_NO": 1}


def test_an_extra_detector_with_wrong_offsets_is_refused() -> None:
    def wrong(text: str, lang: str) -> list[Span]:
        return [Span(start=0, end=5, type=EntityType.NAME, text="Asha ", source=Source.RULE, score=1.0, lang=Lang.EN)]

    gw = Gateway("rules", policy=Policy(extra_detectors=(wrong,)))
    with pytest.raises(ValueError, match="offsets do not match") as e:
        gw.redact("Hello Asha Rao")
    assert "Asha" not in str(e.value)


def test_no_policy_is_exactly_the_old_path() -> None:
    plain = Gateway("rules").redact(LETTER)
    empty = Gateway("rules", policy=Policy()).redact(LETTER)
    assert plain.text == "Please update my records. PAN [PAN_1], mobile [PHONE_1], email [EMAIL_1]."
    assert plain.text.encode() == empty.text.encode()
    assert plain.placeholders == empty.placeholders == ["[PAN_1]", "[PHONE_1]", "[EMAIL_1]"]
    assert (plain.held, plain.hold_reasons, plain.leftovers) == (empty.held, empty.hold_reasons, empty.leftovers)
    assert Gateway("rules").policy is None


def test_a_policy_is_checked_and_frozen() -> None:
    policy = Policy(mask=["PAN", EntityType.EMAIL], allow=[SUPPORT])  # type: ignore[arg-type]
    assert policy.mask == frozenset({EntityType.PAN, EntityType.EMAIL}) and policy.allow == (SUPPORT,)
    assert policy.masks("PAN") and not policy.masks(EntityType.CARD)
    assert policy.allows("Support@Bank.Example") and not policy.allows(CUSTOMER)
    with pytest.raises(AttributeError):
        policy.allow = ()  # type: ignore[misc]
    with pytest.raises(TypeError):
        Policy(allow=SUPPORT)  # type: ignore[arg-type]  # a bare string would allow each character
    with pytest.raises(ValueError, match="never masked"):
        Policy(deny=(("Acme", EntityType.ORG),))
    with pytest.raises(ValueError):
        Policy(mask=frozenset({"NOT_A_TYPE"}))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Policy(extra_detectors=("not callable",))  # type: ignore[arg-type]
