"""configs/thresholds.yaml is the record frozen at G2; the code defaults must say the same."""

from __future__ import annotations

import re
from pathlib import Path

from eval import pass_marks
from privacy_gateway.engine import detect, escalate, hold
from privacy_gateway.engine import model as model_det

CFG = (Path(__file__).resolve().parents[2] / "configs" / "thresholds.yaml").read_text(encoding="utf-8")


def _num(key: str) -> float:
    m = re.search(rf"^\s*{key}:\s*([0-9.]+)", CFG, re.M)
    assert m, key
    return float(m.group(1))


def test_thresholds_match_the_code_defaults() -> None:
    assert _num("model_threshold") == model_det.THRESHOLD
    assert _num("model_id_min_score") == detect.MODEL_ID_MIN_SCORE
    assert (_num("escalate_low"), _num("escalate_high")) == (escalate.LOW, escalate.HIGH)
    assert (_num("hold_low"), _num("hold_high")) == (hold.HOLD_LOW, hold.HOLD_HIGH)
    assert _num("hinglish_name_min") == hold.HINGLISH_NAME_MIN


def test_pass_marks_match_the_scorer() -> None:
    for group, mark in pass_marks.PASS_MARKS.items():
        m = re.search(rf"^\s*{group}:\s*\{{recall: ([0-9.]+), precision_floor: ([0-9.]+)", CFG, re.M)
        assert m, group
        assert (float(m.group(1)), float(m.group(2))) == (mark.recall, mark.precision_floor)
    assert _num("overall_precision_floor") == pass_marks.OVERALL_PRECISION_FLOOR
