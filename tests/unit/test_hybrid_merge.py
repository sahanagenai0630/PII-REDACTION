"""System C merge: a rule that matches only part of an ID must not leave the rest of the ID visible.

Found by eval/robustness.py: with extra hyphens, a line break or look-alike letters the rules match a
fragment, and the model's span over the whole ID used to be dropped. Model spans are given by hand here,
so no model is loaded.
"""

from __future__ import annotations

from pipeline.detect import raw_detect
from pipeline.rules import RawSpan


def _model(text: str, value: str, etype: str, score: float = 0.9) -> RawSpan:
    i = text.index(value)
    return RawSpan(i, i + len(value), etype, score, source="model")


def _covered(text: str, spans: list[RawSpan], value: str) -> bool:
    i = text.index(value)
    mask = [False] * len(text)
    for s in spans:
        for k in range(s.start, s.end):
            mask[k] = True
    return all(mask[k] for k in range(i, i + len(value)) if not text[k].isspace())


def test_iban_split_over_two_lines_is_fully_masked():
    # the IBAN rule sees only the first line (a shape-only fragment); the model sees the whole IBAN
    text = "Please refund to IBAN DE893704004\n40532013000 today."
    value = "DE893704004\n40532013000"
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, value, "IBAN")])
    assert _covered(text, spans, value)


def test_account_number_with_extra_hyphens_is_fully_masked():
    # the account cue rule takes only the first block of digits ("501")
    text = "Kindly credit account no. 501-002-345-678-91 by Friday."
    value = "501-002-345-678-91"
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, value, "ACCOUNT_NO")])
    assert _covered(text, spans, value)


def test_rule_fragment_is_extended_and_keeps_the_rule_type():
    text = "Please call 98450 12763-55 today."
    value = "98450 12763-55"
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, value, "ACCOUNT_NO")])
    assert _covered(text, spans, value)
    hit = [s for s in spans if s.start <= text.index(value) < s.end]
    assert hit and hit[0].type == "PHONE_IN"  # the higher-priority rule type wins


def test_cue_word_inside_a_model_span_is_not_masked():
    text = "My PAN AKRPK4821M is attached."
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, "PAN AKRPK4821M", "PAN")])
    pan = [s for s in spans if s.type == "PAN"]
    assert len(pan) == 1 and text[pan[0].start : pan[0].end] == "AKRPK4821M"


def test_split_pan_letters_are_not_trimmed_away():
    text = "PAN ABCDE\n1234F on file."
    value = "ABCDE\n1234F"
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, "PAN ABCDE\n1234F", "PAN")])
    assert _covered(text, spans, value)
    assert not _covered(text, spans, "PAN ")


def test_name_does_not_swallow_an_overlapping_id():
    text = "I am Rajesh Kumar AKRPK4821M."
    spans = raw_detect(text, "C", "en", model_cache=[_model(text, "Rajesh Kumar AKRPK4821M", "NAME")])
    types = {s.type for s in spans}
    assert "PAN" in types


# ---- 30 Nov: why the hybrid has no ID-shape filter on model spans ----------------------------------------
# A shape filter (drop model "IDs" that lack the ID's format) was tried on 30 Nov to stop ticket numbers being
# masked as PAN. On disguised IDs it lost real ones: the model returns a hyphenated or line-split card number in
# pieces, each too short for a card shape, and no rule catches the disguised form. Leaks cost more than extra
# masks, so the filter was dropped (decision log, 30 Nov). This test keeps it from coming back.


def test_disguised_card_returned_in_pieces_is_fully_masked():
    text = "My card 411-111-111-111-111-1 was charged twice."
    value = "411-111-111-111-111-1"
    i = text.index(value)
    pieces = [  # first 11 characters, then the rest: neither piece has a card number's 13 to 19 digits
        RawSpan(i, i + 12, "CARD", 0.45, source="model"),
        RawSpan(i + 12, i + len(value), "CARD", 0.42, source="model"),
    ]
    spans = raw_detect(text, "C", "en", model_cache=pieces)
    assert _covered(text, spans, value)
