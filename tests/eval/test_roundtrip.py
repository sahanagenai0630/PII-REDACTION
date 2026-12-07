"""Round-trip study on the offline stub LLM: counts, baseline rules, nothing personal in the output."""

from __future__ import annotations

import json

import pytest

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.span import Lang, Source, Span
from eval import roundtrip
from privacy_gateway.engine import llm


def _rec(doc_id: str, text: str, gold: list[tuple[str, str]], canary: bool = False) -> DatasetRecord:
    ents = [
        {"start": text.index(v), "end": text.index(v) + len(v), "type": t, "value": v, "canonical": v} for t, v in gold
    ]
    return DatasetRecord.model_validate(
        {
            "doc_id": doc_id,
            "template_id": "t",
            "split": "dev",
            "lang": "en",
            "doc_type": "complaint",
            "text": text,
            "entities": ents,
            "meta": {"seed": 1, "generator_version": "test", "canary": canary},
        }
    )


def _span(text: str, value: str, etype: str) -> Span:
    s = text.index(value)
    return Span(
        start=s,
        end=s + len(value),
        type=etype,
        text=value,
        source=Source.RULE,
        score=0.95,
        lang=Lang.EN,
        validated=None,
    )


@pytest.fixture()
def stub(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_PROVIDER", "stub")
    monkeypatch.setenv("SYNTHETIC_ONLY", "true")
    monkeypatch.setattr(llm, "BASELINE_CALLS", 0)


def test_study_counts_and_excludes_canary_letters(stub: None) -> None:
    a = _rec(
        "d000001", "I am Asha Rao, account 50100234567891.", [("NAME", "Asha Rao"), ("ACCOUNT_NO", "50100234567891")]
    )
    canary = _rec("d000002", "I am Zed Canary, account 77700011122233.", [("NAME", "Zed Canary")], canary=True)
    preds = {"d000001": [_span(a.text, "Asha Rao", "NAME"), _span(a.text, "50100234567891", "ACCOUNT_NO")]}
    st = roundtrip.run([a, canary], preds, "C", n_intent=5, n_reply=5, seed=1)
    assert st.canary_letters_excluded == 1 and st.candidates == 1 and st.held_skipped == 0
    assert st.intent_letters == 1 and st.reply_letters == 1 and st.baseline_calls == 2
    assert st.real_values_in_raw_reply == 0 and st.invented == 0
    assert st.restored >= 1  # the stub greets [NAME_1], which is restored
    md = roundtrip.to_markdown(st, "dev")
    assert "Asha Rao" not in md and "50100234567891" not in md
    assert "Asha Rao" not in json.dumps(st.__dict__)


def test_baseline_mode_refuses_outside_its_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "LLM_PROVIDER", "stub")
    monkeypatch.setenv("SYNTHETIC_ONLY", "true")
    with pytest.raises(llm.BaselineRefused):
        llm.complete_baseline("summarise", "hello", frozenset(), eval_run=False)
    with pytest.raises(llm.BaselineRefused):
        llm.complete_baseline("summarise", "token CANARY-1 inside", frozenset({"CANARY-1"}), eval_run=True)
    monkeypatch.setenv("SYNTHETIC_ONLY", "false")
    with pytest.raises(llm.BaselineRefused):
        llm.complete_baseline("summarise", "hello", frozenset(), eval_run=True)
