"""Robustness perturbations keep the gold labels exact (offsets move with the edits)."""

from __future__ import annotations

import random

import pytest

from privacy_gateway.contracts.dataset import DatasetRecord
from eval import robustness as rb


def _rec(doc_id: str) -> DatasetRecord:
    text = "Dear Sir, I am Asha Rao, call me on 9845012763 or account 50100234567891. Thanks."
    gold = [("NAME", "Asha Rao"), ("PHONE_IN", "9845012763"), ("ACCOUNT_NO", "50100234567891")]
    ents = [
        {"start": text.index(v), "end": text.index(v) + len(v), "type": t, "value": v, "canonical": v} for t, v in gold
    ]
    return DatasetRecord.model_validate(
        {"doc_id": doc_id, "template_id": "t", "split": "dev", "lang": "en", "doc_type": "complaint", "text": text,
         "entities": ents, "meta": {"seed": 1, "generator_version": "test", "canary": False}}
    )  # fmt: skip


@pytest.mark.parametrize("name", sorted(rb.PERTURBATIONS))
def test_perturbed_gold_still_points_at_the_changed_value(name: str) -> None:
    rec = _rec("d000001")
    letter = rb.PERTURBATIONS[name](rec, random.Random(1))
    assert len(letter.gold) == 3
    for s, e, t in letter.gold:
        piece = letter.text[s:e]
        assert piece.strip() and not piece.startswith(" ")
    if name == "spelled_digits":
        assert "nine eight four" in letter.text and letter.touched == {1}
    if name == "split_ids":
        s, e, _ = letter.gold[2]
        assert letter.text[s:e].replace(" ", "").replace("\n", "").replace("-", "") == "50100234567891"
    if name == "devanagari_digits":
        s, e, _ = letter.gold[1]
        assert letter.text[s:e] == "९८४५०१२७६३"


def test_long_threads_shift_offsets() -> None:
    recs = [_rec(f"d00000{i}") for i in range(1, 7)]
    (thread,) = rb.long_threads(recs)
    assert len(thread.gold) == 18
    assert all(thread.text[s:e] in ("Asha Rao", "9845012763", "50100234567891") for s, e, _ in thread.gold)
