from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from privacy_gateway.contracts import EntityType, Source, Span
from tests.contract.conftest import LETTER_ENTITIES


def _span(**kw: object) -> Span:
    base: dict[str, object] = {
        "start": 15, "end": 27, "type": "NAME", "text": "Rajesh Kumar",
        "source": "model", "score": 0.93, "lang": "en",
    }  # fmt: skip
    base.update(kw)
    return Span.model_validate(base)


def test_claude_md_example_span_parses() -> None:
    raw = json.loads(
        '{"start": 18, "end": 30, "type": "NAME", "text": "Rajesh Kumar", '
        '"source": "model", "score": 0.93, "lang": "en", "validated": null}'
    )
    s = Span.model_validate(raw)
    assert s.type is EntityType.NAME and s.validated is None


def test_sample_letter_offsets_match(letter: str) -> None:
    for start, end, t, value in LETTER_ENTITIES:
        validated = True if t in {"PAN", "AADHAAR", "PHONE_IN"} else None
        source = "rule" if validated or t == "ACCOUNT_NO" else "model"
        s = _span(start=start, end=end, type=t, text=value, source=source, validated=validated)
        assert s.matches(letter)


def test_value_never_in_repr_or_str() -> None:
    s = _span(text="AKRPK4821M", start=33, end=43, type="PAN", source="rule", validated=True)
    assert "AKRPK4821M" not in repr(s)
    assert "AKRPK4821M" not in str(s)
    assert "PAN" in repr(s)


def test_shape_only_rule_span_for_the_briefs_pan() -> None:
    # the brief's example PAN fails the holder-type check but must still be masked
    s = _span(start=0, end=10, type="PAN", text="ABCDE1234F", source="rule", score=0.6, validated=False)
    assert s.validated is False


@pytest.mark.parametrize(
    "kw",
    [
        {"end": 15},  # empty
        {"end": 10},  # end before start
        {"text": "Rajesh"},  # length mismatch
        {"validated": True},  # model span with a validated flag
        {"source": "gold"},  # gold with a score
        {"source": "rule", "score": None},  # prediction without a score
        {"score": 1.5},
        {"lang": "xx"},
        {"type": "PASSWORD"},  # not an entity type (SSN became an MVP type, outside POC scoring)
        {"extra": 1},
    ],
)
def test_invalid_spans_rejected(kw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _span(**kw)


def test_gold_span_has_no_score() -> None:
    s = _span(source="gold", score=None)
    assert s.source is Source.GOLD


def test_offsets_are_code_points_devanagari_and_emoji() -> None:
    text = "नमस्ते 🙏 मेरा नाम सुनीता शर्मा है"
    value = "सुनीता शर्मा"
    start = text.index(value)
    s = _span(start=start, end=start + len(value), text=value, lang="hi")
    assert s.matches(text)
    # the emoji is one code point in Python; JS text.slice would count it as two,
    # which is why the UI must slice with Array.from(text)
    assert len("🙏") == 1 and len("🙏".encode("utf-16-le")) // 2 == 2


def test_span_is_immutable() -> None:
    s = _span()
    with pytest.raises(ValidationError):
        s.start = 0  # type: ignore[misc]
