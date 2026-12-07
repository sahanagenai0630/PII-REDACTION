"""eval/robustness_adversarial.py: every rewrite keeps exact gold offsets, and only structured IDs are rewritten."""

from __future__ import annotations

import pytest

from privacy_gateway.contracts.dataset import DatasetRecord
from eval.robustness_adversarial import PERTURBATIONS, masked, perturb

TEXT = "I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 3588 1399 8697."


def _rec() -> DatasetRecord:
    ents = []
    for value, etype in (("Rajesh Kumar", "NAME"), ("AKRPK4821M", "PAN"), ("3588 1399 8697", "AADHAAR")):
        i = TEXT.index(value)
        ents.append({"start": i, "end": i + len(value), "type": etype, "value": value, "canonical": value})
    return DatasetRecord.model_validate(
        {
            "doc_id": "d000001",
            "template_id": "t",
            "split": "dev",
            "lang": "en",
            "doc_type": "complaint",
            "text": TEXT,
            "entities": ents,
            "meta": {"seed": 1, "generator_version": "t"},
        }
    )


@pytest.mark.parametrize("name", list(PERTURBATIONS))
def test_offsets_stay_exact_and_names_untouched(name):
    text, gold = perturb(_rec(), PERTURBATIONS[name])
    assert "Rajesh Kumar" in text
    assert [g[2] for g in gold] == ["PAN", "AADHAAR"]
    for start, end, _ in gold:
        assert text[start:end] == PERTURBATIONS[name]({"PAN": "AKRPK4821M", "AADHAAR": "3588 1399 8697"}[_])


def test_masked_ignores_invisible_characters():
    text, gold = perturb(_rec(), PERTURBATIONS["zero_width"])
    pan = gold[0]
    visible_only = [(pan[0], pan[0] + 5), (pan[0] + 6, pan[1])]  # skips the zero-width char in the middle
    assert masked(text, visible_only, pan)
    assert not masked(text, [(pan[0], pan[0] + 3)], pan)
