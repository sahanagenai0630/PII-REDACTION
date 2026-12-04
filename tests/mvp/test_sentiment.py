"""Sentiment: answer format, grounding (hallucination control), word-list baseline."""

from __future__ import annotations

import json

from mvp import sentiment
from mvp.sentiment import Aspect, SentimentResult

GOOD = {
    "overall": "negative",
    "confidence": 0.8,
    "aspects": [{"aspect": "staff", "sentiment": "negative", "evidence": "the agent was rude"}],
    "urgency": "high",
    "signals": ["staff_complaint", "made_up_signal"],
    "summary": "[NAME_1] is unhappy with the agent.",
}


def test_parse_accepts_valid_json_with_fences_and_drops_unknown_signals() -> None:
    r = sentiment.parse("```json\n" + json.dumps(GOOD) + "\n```")
    assert r is not None
    assert r.signals == ["staff_complaint"]


def test_parse_finds_json_inside_text() -> None:
    assert sentiment.parse("Here you go: " + json.dumps(GOOD) + " hope it helps") is not None


def test_parse_rejects_bad_labels_and_garbage() -> None:
    bad = dict(GOOD, overall="furious")
    assert sentiment.parse(json.dumps(bad)) is None
    assert sentiment.parse("not json at all") is None
    assert sentiment.parse("[1, 2]") is None
    assert sentiment.parse(json.dumps(dict(GOOD, confidence=3))) is None


def test_grounding_drops_judgements_whose_quote_is_not_in_the_text() -> None:
    text = "Honestly, the agent was rude and the app kept crashing."
    res = SentimentResult(
        overall="negative",
        confidence=0.9,
        aspects=[
            Aspect(aspect="staff", sentiment="negative", evidence="the agent was rude"),
            Aspect(aspect="price", sentiment="negative", evidence="far too expensive"),  # not in the text
        ],
        urgency="medium",
        signals=[],
        summary="x",
    )
    kept, dropped = sentiment.check_grounding(res, text)
    assert [a.aspect for a in kept.aspects] == ["staff"]
    assert [a.aspect for a in dropped] == ["price"]


def test_grounding_tolerates_case_quotes_and_placeholders() -> None:
    text = "[NAME_1] said: “The courier didn’t turn up.”"
    assert sentiment.grounded("the courier didn't turn up", text)
    assert sentiment.grounded("[NAME_1] said", text)
    assert not sentiment.grounded("[NAME_2] said", text)


def test_baseline_examples() -> None:
    assert sentiment.baseline("Great service, thank you so much!").overall == "positive"
    neg = sentiment.baseline("The delivery was late and the staff were rude. I want a refund or I'll leave.")
    assert neg.overall == "negative"
    assert neg.urgency == "high"
    assert {"refund_request", "churn_risk"} <= set(neg.signals)
    assert sentiment.baseline("Please update my address.").overall == "neutral"
    assert sentiment.baseline("Not good at all.").overall == "negative"  # negation flips


def test_baseline_mixed() -> None:
    r = sentiment.baseline("The staff were friendly and helpful. But the delivery was late and the box was damaged.")
    assert r.overall in ("mixed", "negative")
    assert {a.aspect for a in r.aspects} >= {"staff", "delivery"}


def test_opposite() -> None:
    assert sentiment.opposite("positive", "negative")
    assert not sentiment.opposite("mixed", "negative")


def test_schema_lists_the_same_labels_as_the_model() -> None:
    props = sentiment.SCHEMA["properties"]
    assert set(props["signals"]["items"]["enum"]) == set(sentiment.SIGNALS)
    assert set(props["aspects"]["items"]["properties"]["aspect"]["enum"]) == set(sentiment.ASPECTS)


def test_signal_cues_match_whole_words_only() -> None:
    sig = sentiment.baseline("Thank you, the issue is resolved. Staff showed great courtesy, against all odds.").signals
    assert "legal_threat" not in sig and "repeat_issue" not in sig
    assert "legal_threat" in sentiment.baseline("I will sue you in court.").signals
    assert "escalation_threat" not in sentiment.baseline("My relationship manager approved it.").signals
