"""The opt-in "chat" profile: fewer holds on short prompts, and the default left exactly as it was.

"letters" is the evaluated profile and stays the default everywhere. "chat" relaxes two things in the
leftover scan (ISO dates and timestamps, digits behind a neutral letter prefix), uses a stricter language
guess, and in the hybrid detector drops a few model false alarms and over-wide rule addresses. A bare
run of eight or more digits is held under both. All data is made up.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from privacy_gateway.contracts.span import Lang
from privacy_gateway.engine import detect, hold
from privacy_gateway.engine.detect import guess_lang_chat, merge, raw_detect
from privacy_gateway.engine.rules import RawSpan

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
needs_pack = pytest.mark.skipif(not (PACK / "manifest.json").is_file(), reason="model pack not built")


def _held(text: str, profile: str) -> bool:
    return hold.decide([], text, Lang.EN, profile=profile).held


def _model(text: str, value: str, etype: str, score: float = 0.9) -> RawSpan:
    i = text.index(value)
    return RawSpan(i, i + len(value), etype, score, source="model")


# ---------------------------------------------------------------- the interface
def test_profiles_are_letters_and_chat_and_letters_is_the_default() -> None:
    assert hold.PROFILES == ("letters", "chat")
    text = "Today is 2026-12-07."
    assert hold.leftover_scan(text) == hold.leftover_scan(text, profile="letters") == ["long_digit_run"]
    assert hold.decide([], text, Lang.EN) == hold.decide([], text, Lang.EN, profile="letters")


def test_an_unknown_profile_is_refused_everywhere() -> None:
    with pytest.raises(ValueError, match="strict"):
        hold.leftover_scan("hello", profile="strict")
    with pytest.raises(ValueError, match="strict"):
        hold.decide([], "hello", Lang.EN, profile="strict")
    with pytest.raises(ValueError, match="strict"):
        detect.detect("hello", "A", "en", profile="strict")
    with pytest.raises(ValueError, match="strict"):
        raw_detect("hello", "A", "en", profile="strict")
    with pytest.raises(ValueError, match="strict"):
        merge([], "C", profile="strict")


def test_profile_is_keyword_only() -> None:
    with pytest.raises(TypeError):
        hold.leftover_scan("hello", "chat")  # type: ignore[misc]
    with pytest.raises(TypeError):
        detect.detect("hello", "A", "en", "chat")  # type: ignore[misc]


# ---------------------------------------------------------------- leftover scan
def test_an_iso_date_is_held_under_letters_and_not_under_chat() -> None:
    assert _held("Today is 2026-12-07.", "letters")
    assert not _held("Today is 2026-12-07.", "chat")


def test_a_bare_eight_digit_number_is_held_under_both() -> None:
    for profile in hold.PROFILES:
        assert _held("Batch 20261207 failed.", profile)
        assert "long_digit_run" in hold.leftover_scan("Batch 20261207 failed.", profile=profile)


@pytest.mark.parametrize(
    "text",
    [
        "Started 2026-12-07 14:30:00, finished 2026-12-07 14:42:19.",
        'Tool result: {"updated_at": "2026-11-30T09:15:42Z"}',
        "Logged at 2026-11-30T09:15:42.123456+05:30 by the scheduler.",
        "Order ORD-20261207 has not shipped.",
        "Invoice INV-2026-000184 is overdue.",
        "Ticket tkt-88213455 was reopened.",
    ],
)
def test_chat_ignores_timestamps_and_prefixed_references(text: str) -> None:
    assert _held(text, "letters")
    assert not _held(text, "chat")


@pytest.mark.parametrize(
    "text",
    [
        "Reference 2026-13-07 looks wrong.",  # month 13: not a date
        "Reference 2026-02-30 looks wrong.",  # no 30 February
        "At 2026-12-07 25:61:00 the job ran.",  # not a time
        "Number 2026-12-071 is on the form.",  # more digits glued on
        "Code 20261207 again.",  # no separators: just eight digits
        "Number 2026 12 07 55 is on the form.",  # spaces, not an ISO date
        "She was born 1988-04-03 in Leeds.",  # a date of birth cue keeps the hold
        "DOB: 1988-04-03",
        "Call 98450-12763-55 today.",  # no letter prefix
        "X-12345678 is the code.",  # one letter is not a prefix
        "ORD-1234 5678 9012 3456 was charged.",  # spaces inside: card-like, not a reference
        "ORD 20261207 has not shipped.",  # not glued by a hyphen
        "card-4111111111111112 was declined.",  # the prefix names an identifier
        "aadhaar-234567890123 is on file.",
        "acct-5010023456 is closed.",
        "phone-9845012763 is unreachable.",
        "Epoch 1765065600 is a timestamp too, but a bare number.",
    ],
)
def test_chat_still_holds_everything_else(text: str) -> None:
    assert _held(text, "chat")
    assert _held(text, "letters")


def test_chat_never_holds_what_letters_lets_through() -> None:
    samples = [
        "Write a haiku about spring.",
        "Order ORD-20261207 shipped on 2026-12-07.",
        "Reach me at someone@example.com.",
        "PAN ABCDE1234F is on file.",
        "Mr Smith called.",
        "Number 448120996312 was declined.",
    ]
    for text in samples:
        assert set(hold.leftover_scan(text, profile="chat")) <= set(hold.leftover_scan(text, profile="letters"))


def test_the_other_leftover_kinds_are_the_same_under_chat() -> None:
    for text, kind in [
        ("Reach me at someone@example.com.", "email_or_upi_like"),
        ("PAN ABCDE1234F is on file.", "pan_shape"),
        ("Mr Smith called.", "title_then_capitalised_word"),
        ("Number 448120996312 was declined.", "aadhaar_shape_checksum_failed"),
    ]:
        assert kind in hold.leftover_scan(text, profile="chat")


def test_a_masked_value_next_to_a_date_does_not_change_the_date_rule() -> None:
    text = "Card [CARD_1] was charged on 2026-12-01."
    assert _held(text, "letters") and not _held(text, "chat")


# ---------------------------------------------------------------- language guess
def test_an_english_one_liner_is_english() -> None:
    assert guess_lang_chat("Write a haiku about spring.") == "en"
    assert detect.guess_lang("Write a haiku about spring.") == "hi-Latn"  # the letters guess: " hai" in "haiku"


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Explain the difference between a list and a tuple.", "en"),
        ("Is the el camino route open?", "en"),  # one foreign word is not enough
        ("Hello", "en"),
        ("", "en"),
        ("Ich möchte bitte meine Adresse ändern und danke im Voraus.", "de"),
        ("Bonjour, je voudrais changer mon adresse, merci.", "fr"),
        ("Hola, por favor cambie mi dirección, gracias.", "es"),
        ("Mera naam Arjun hai, kripya mujhe call karein.", "hi-Latn"),
        ("मेरा नाम अर्जुन है", "hi"),
        ("Please update मेरा पता today", "hi"),  # Devanagari anywhere still means Hindi
    ],
)
def test_chat_language_guess(text: str, lang: str) -> None:
    assert guess_lang_chat(text) == lang


def test_english_wins_a_tie_and_one_hit_is_not_enough() -> None:
    assert guess_lang_chat("je et the and") == "en"  # two French words, two English words
    assert guess_lang_chat("je voudrais") == "en"  # one French word of the list
    assert guess_lang_chat("je et") == "fr"
    assert guess_lang_chat("jet set") == "en"  # whole words only: "je" inside "jet" does not count


# ---------------------------------------------------------------- hybrid filters (model spans given by hand)
def test_chat_drops_model_emails_and_upi_ids_without_an_at_sign() -> None:
    text = "Write a welcome email for the new course and mention the upi option."
    cache = [_model(text, "welcome email", "EMAIL"), _model(text, "upi option", "UPI")]
    assert {s.type for s in raw_detect(text, "C", "en", model_cache=cache)} == {"EMAIL", "UPI"}
    assert raw_detect(text, "C", "en", model_cache=cache, profile="chat") == []


def test_chat_keeps_a_real_email_found_by_the_model() -> None:
    text = "Write to someone(at)example.com or someone@example.com today."
    cache = [_model(text, "someone@example.com", "EMAIL")]
    spans = raw_detect(text, "C", "en", model_cache=cache, profile="chat")
    assert [text[s.start : s.end] for s in spans] == ["someone@example.com"]


@pytest.mark.parametrize(
    "phrase",
    ["you", "users", "The team", "students", "people", "a developer", "the customer", "3 students", "ten developers"],
)
def test_chat_drops_role_and_group_nouns_tagged_as_a_person(phrase: str) -> None:
    text = f"Explain this so that {phrase} can follow along."
    cache = [_model(text, phrase, "NAME")]
    assert raw_detect(text, "C", "en", model_cache=cache, profile="chat") == []


def test_letters_keeps_them_as_before() -> None:
    text = "Explain this so that users can follow along."
    cache = [_model(text, "users", "NAME")]
    assert [(s.type, text[s.start : s.end]) for s in raw_detect(text, "C", "en", model_cache=cache)] == [
        ("NAME", "users")
    ]


@pytest.mark.parametrize("phrase", ["Asha Rao", "Team Lead Asha", "User Kumar", "3 Musketeers", "Maria"])
def test_chat_keeps_real_looking_names(phrase: str) -> None:
    text = f"Please ask {phrase} about it."
    cache = [_model(text, phrase, "NAME")]
    spans = raw_detect(text, "C", "en", model_cache=cache, profile="chat")
    assert [(s.type, text[s.start : s.end]) for s in spans] == [("NAME", phrase)]


def test_the_chat_filters_do_not_touch_the_model_only_system() -> None:
    text = "Explain this to users."
    cache = [_model(text, "users", "NAME")]
    assert len(raw_detect(text, "B", "en", model_cache=cache, profile="chat")) == 1  # B stays raw


SENTENCE = (
    "Bonjour, je m'appelle Claire Dubois, mon téléphone est le 06 12 34 56 78 et mon IBAN est "
    "FR76 3000 6000 0112 3456 7890 189, j'habite 12 rue de la Paix, 75002 Paris."
)


def test_chat_stops_a_rule_address_from_swallowing_the_sentence() -> None:
    cache = [_model(SENTENCE, "Claire Dubois", "NAME"), _model(SENTENCE, "12 rue de la Paix, 75002 Paris", "ADDRESS")]
    letters = raw_detect(SENTENCE, "C", "fr", model_cache=[RawSpan(**vars(s)) for s in cache])
    assert len(letters) == 1  # the default: one span from the name to the postcode (unchanged behaviour)
    chat = raw_detect(SENTENCE, "C", "fr", model_cache=[RawSpan(**vars(s)) for s in cache], profile="chat")
    assert [(s.type, SENTENCE[s.start : s.end]) for s in chat] == [
        ("NAME", "Claire Dubois"),
        ("PHONE_EU", "06 12 34 56 78"),
        ("IBAN", "FR76 3000 6000 0112 3456 7890 189"),
        ("ADDRESS", "12 rue de la Paix, 75002 Paris"),
    ]


def test_chat_keeps_a_rule_address_that_agrees_with_the_model() -> None:
    text = "Please deliver to 14 Lake View Road, Pune 411001 tomorrow."
    cache = [_model(text, "14 Lake View Road, Pune", "ADDRESS")]
    spans = raw_detect(text, "C", "en", model_cache=cache, profile="chat")
    assert len(spans) == 1 and spans[0].type == "ADDRESS"
    assert "411001" in text[spans[0].start : spans[0].end]  # the rule's postcode still extends the model span


def test_chat_drops_a_rule_address_much_longer_than_the_models() -> None:
    text = "The parcel for the warehouse team goes out on Monday morning to 14 Lake View Road, Pune 411001."
    cache = [_model(text, "14 Lake View Road, Pune 411001", "ADDRESS")]
    letters = raw_detect(text, "C", "en", model_cache=[RawSpan(**vars(s)) for s in cache])
    chat = raw_detect(text, "C", "en", model_cache=[RawSpan(**vars(s)) for s in cache], profile="chat")
    assert text[letters[0].start : letters[0].end].startswith("The parcel")
    assert [text[s.start : s.end] for s in chat] == ["14 Lake View Road, Pune 411001"]


def test_chat_keeps_a_rule_address_when_the_model_found_none() -> None:
    text = "Please deliver to 14 Lake View Road, Pune 411001 tomorrow."
    for system in ("A", "C"):
        spans = raw_detect(text, system, "en", model_cache=[], profile="chat")
        assert [s.type for s in spans] == ["ADDRESS"]


def test_rules_only_detection_is_the_same_under_both_profiles() -> None:
    text = "My name is Rajesh Kumar, PAN AKRPK4821M, phone 98450 12763, address is 12 MG Road, Pune 411001."
    a, _ = detect.detect(text, "A", "en")
    b, _ = detect.detect(text, "A", "en", profile="chat")
    assert a == b and {s.type.value for s in a} >= {"NAME", "PAN", "PHONE_IN", "ADDRESS"}


# ---------------------------------------------------------------- spans that overlap after mapping back
def test_spans_that_overlap_in_the_original_text_are_joined() -> None:
    from privacy_gateway.engine.detect import _join_overlaps

    name = RawSpan(0, 5, "NAME", 0.6)
    pan = RawSpan(5, 15, "PAN", 0.98, validated=True)
    apart = [(0, 5, name), (6, 16, pan)]
    assert _join_overlaps(apart, "C") is apart  # nothing overlaps: returned as it is
    joined = _join_overlaps([(0, 5, name), (4, 14, pan)], "C")
    assert [(s, e, r.type) for s, e, r in joined] == [(0, 14, "PAN")]  # union of the range, the stronger type
    joined = _join_overlaps([(4, 14, pan), (0, 5, name), (20, 25, name)], "A")
    assert [(s, e, r.type) for s, e, r in joined] == [(0, 14, "PAN"), (20, 25, "NAME")]


def test_detect_returns_no_overlapping_spans_for_text_that_expands_when_normalised() -> None:
    # "ﬁ" (one character) becomes "fi" (two) when normalised; spans around it must not overlap afterwards
    text = "My name is Asha Rao, email ﬁona.shah@example.com and ﬁona@okaxis, PAN AKRPK4821M."
    spans, _ = detect.detect(text, "A", "en")
    ordered = sorted(spans, key=lambda s: s.start)
    assert all(a.end <= b.start for a, b in zip(ordered, ordered[1:], strict=False))
    assert all(text[s.start : s.end] == s.text for s in spans)
    assert any(s.type.value == "EMAIL" for s in spans)


# ---------------------------------------------------------------- with the real model
PACK_CASES = {
    "fr": (
        SENTENCE,
        {"NAME": "Claire Dubois", "PHONE_EU": "06 12 34 56 78", "IBAN": "FR76 3000 6000 0112 3456 7890 189"},
    ),
    "de": (
        "Hallo, ich heiße Lukas Brandt, meine Telefonnummer ist 0151 23456789 und meine IBAN lautet "
        "DE89 3704 0044 0532 0130 00, ich wohne in der Hauptstraße 5, 10115 Berlin.",
        {"NAME": "Lukas Brandt", "PHONE_EU": "0151 23456789", "IBAN": "DE89 3704 0044 0532 0130 00"},
    ),
}


@needs_pack
def test_one_sentence_keeps_name_phone_and_iban_as_separate_placeholders() -> None:
    code = (
        "import json, sys\n"
        "from privacy_gateway.engine.detect import detect, guess_lang_chat\n"
        "from privacy_gateway.engine.tokenise import redact\n"
        "out = {}\n"
        "for key, text in json.loads(sys.argv[1]).items():\n"
        "    lang = guess_lang_chat(text)\n"
        "    spans, _ = detect(text, 'C', lang, profile='chat')\n"
        "    out[key] = {'lang': lang, 'spans': [[s.type.value, s.text] for s in spans],\n"
        "                'masked': redact(text, spans).redacted_text}\n"
        "print(json.dumps(out))\n"
    )
    texts = {key: text for key, (text, _) in PACK_CASES.items()}
    env = {**os.environ, "PII_MODEL_PACK": str(PACK), "HF_HUB_OFFLINE": "1"}
    env.pop("PG_MODEL_BACKEND", None)
    env.pop("PII_MODEL_BACKEND", None)
    out = subprocess.run(
        [sys.executable, "-c", code, json.dumps(texts)], cwd=ROOT, capture_output=True, text=True, timeout=300, env=env
    )
    assert out.returncode == 0, out.stderr[-2000:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    for key, (text, want) in PACK_CASES.items():
        got = result[key]
        assert got["lang"] == key
        for etype, value in want.items():
            assert [etype, value] in got["spans"], (key, etype)
            assert value not in got["masked"]
        placeholders = {t for t, _ in got["spans"]}
        assert {"NAME", "PHONE_EU", "IBAN", "ADDRESS"} <= placeholders
        assert len(got["spans"]) == 4  # four separate placeholders, not one long one
