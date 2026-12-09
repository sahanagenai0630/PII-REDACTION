"""System C merge: a rule that matches only part of an ID must not leave the rest of the ID visible.

Found by eval/robustness.py: with extra hyphens, a line break or look-alike letters the rules match a
fragment, and the model's span over the whole ID used to be dropped. Model spans are given by hand here,
so no model is loaded.
"""

from __future__ import annotations

from privacy_gateway.engine.detect import raw_detect
from privacy_gateway.engine.rules import RawSpan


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


def test_id_shape_check_accepts_lookalike_digits_but_not_ticket_numbers():
    from privacy_gateway.engine.detect import _has_id_shape

    assert _has_id_shape("AADHAAR", "3588 l399 8697")  # OCR l for 1
    assert _has_id_shape("AADHAAR", "35881З99869О".replace("З", "3"))  # Cyrillic О for 0
    assert _has_id_shape("CARD", "5326-2705-86O2-1458")
    assert _has_id_shape("IBAN", "DE89 37O4 0044 0532 0130 00")  # BBAN may hold letters anyway
    assert _has_id_shape("IBAN", "ESO1 2345 6789 0123 4567 8901")  # O in the check digits
    assert _has_id_shape("PAN", "АKRPK4821M")  # Cyrillic А
    assert not _has_id_shape("PAN", "SR12345678")  # ticket number labelled PAN by the model
    assert not _has_id_shape("AADHAAR", "SR1234567890")  # letters that are not digit look-alikes
    assert not _has_id_shape("CARD", "OD446809914267")  # order number labelled CARD by the model


def test_the_default_profile_is_letters_and_gives_the_same_spans():
    text = "Please call 98450 12763-55 today, PAN AKRPK4821M, for the users."
    cache = [_model(text, "98450 12763-55", "ACCOUNT_NO"), _model(text, "users", "NAME", 0.9)]

    def run(**kw):
        spans = raw_detect(text, "C", "en", model_cache=[RawSpan(**vars(s)) for s in cache], **kw)
        return [(s.start, s.end, s.type, s.score, s.source, s.validated) for s in spans]

    assert run() == run(profile="letters")
    assert run() != run(profile="chat")  # "users" is only dropped under the opt-in profile
