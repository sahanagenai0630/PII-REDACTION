"""Review-layer curve: counts held letters and leaks caught by a perfect reviewer."""

from __future__ import annotations

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.span import Lang, Source, Span
from eval.review_curve import SETTINGS, curve


def _rec(doc_id: str, text: str, gold: list[tuple[str, str]]) -> DatasetRecord:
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
            "meta": {"seed": 1, "generator_version": "test", "canary": False},
        }
    )


def _span(text: str, value: str, etype: str, score: float, source: Source = Source.MODEL) -> Span:
    s = text.index(value)
    return Span(
        start=s, end=s + len(value), type=etype, text=value, source=source, score=score, lang=Lang.EN, validated=None
    )


def test_curve_counts_held_leaked_and_caught() -> None:
    clean = _rec("d000001", "I am Asha Rao.", [("NAME", "Asha Rao")])
    unsure = _rec("d000002", "I am Ravi Iyer.", [("NAME", "Ravi Iyer")])
    leak = _rec("d000003", "From Meena Das, ref 4521 8890 12.", [("NAME", "Meena Das")])
    preds = {
        "d000001": [_span(clean.text, "Asha Rao", "NAME", 0.95)],
        "d000002": [_span(unsure.text, "Ravi Iyer", "NAME", 0.6)],
        "d000003": [],
    }
    rows = {r.setting: r for r in curve([clean, unsure, leak], preds)}
    default, off = rows[SETTINGS[0][0]], rows["band off"]
    assert (default.letters, default.held, default.leaked, default.leaked_and_held) == (3, 2, 1, 1)
    assert default.leak_after == 0.0  # the leaked letter was held (long digit run), so a reviewer catches it
    assert (off.held, off.leaked_and_held) == (1, 1)  # without the band only d3 is held
