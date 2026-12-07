"""System D: the local LLM check on the uncertain band, with a fake judge (no Ollama needed)."""

from __future__ import annotations

import pytest

from privacy_gateway.engine import escalate as esc
from privacy_gateway.engine.rules import RawSpan

TEXT = "Dear Customer Care team, I am Asha Verma and my order was late."


def _span(value: str, score: float, source: str = "model") -> RawSpan:
    s = TEXT.index(value)
    return RawSpan(s, s + len(value), "NAME", score, source)


@pytest.fixture(autouse=True)
def _fresh() -> None:
    esc._cache.clear()


def test_only_uncertain_model_spans_are_asked() -> None:
    asked: list[str] = []

    def judge(excerpt: str) -> bool:
        asked.append(excerpt)
        return True

    spans = [_span("Asha Verma", 0.95), _span("Customer Care", 0.30), _span("Dear", 0.6, source="rule")]
    out = esc.escalate(TEXT, spans, judge)
    assert asked == [] and out == spans


def test_llm_can_unmask_a_false_positive_and_confirms_the_rest() -> None:
    spans = [_span("Customer Care", 0.6), _span("Asha Verma", 0.7)]
    out = esc.escalate(TEXT, spans, lambda ex: "<<<Asha Verma>>>" in ex)
    assert [TEXT[s.start : s.end] for s in out] == ["Asha Verma"]
    assert out[0].source == "llm"


def test_any_failure_keeps_the_span_masked() -> None:
    spans = [_span("Customer Care", 0.6)]
    out = esc.escalate(TEXT, spans, lambda ex: None)
    assert out == spans and out[0].source == "model"


def test_excerpt_marks_the_candidate_with_context() -> None:
    ex = esc._excerpt(TEXT, _span("Asha Verma", 0.6))
    assert "I am <<<Asha Verma>>> and my order" in ex


def test_judge_fails_closed_when_ollama_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(esc.llm, "ollama_model", lambda: None)
    assert esc.ollama_judge("x <<<y>>> z") is None
