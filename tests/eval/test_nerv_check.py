"""Cross-check our strict and lenient counts against nervaluate where the two definitions agree,
and pin down the cases where they don't (documented in eval/nerv_check.py)."""

from __future__ import annotations

from eval.nerv_check import nervaluate_counts
from eval.score import score
from tests.eval.conftest import LETTER, LETTER_ENTITIES, make_record, pred

TAGS = ["NAME", "PAN", "AADHAAR", "ACCOUNT_NO", "PHONE_IN"]


def _gold() -> list[tuple[int, int, str]]:
    return [(s, e, t) for s, e, t, _ in LETTER_ENTITIES]


def test_counts_agree_on_one_to_one_predictions() -> None:
    amount = LETTER.index("Rs 45,000")
    preds = [
        (15, 27, "NAME"),  # exact
        (33, 42, "PAN"),  # overlaps, wrong end
        (53, 67, "AADHAAR"),  # exact
        (158, 164, "NAME"),  # overlaps
        (amount, amount + 9, "ACCOUNT_NO"),  # spurious
        (211, 226, "PHONE_IN"),  # exact
    ]  # missed: account 4521, Sunita
    ours = score([make_record()], {"d000001": [pred(s, e, t) for s, e, t in preds]}, system="C")
    nerv = nervaluate_counts([_gold()], [preds], TAGS)
    for tag in TAGS:
        c = ours.cells[(tag, "en")]
        assert nerv[tag]["strict"]["correct"] == c.strict.tp_gold == c.strict.tp_pred, tag
        assert nerv[tag]["strict"]["possible"] == c.n, tag
        assert nerv[tag]["strict"]["actual"] == c.n_pred, tag
        assert nerv[tag]["ent_type"]["correct"] == c.lenient.tp_gold, tag


def test_end_offset_convention() -> None:
    """Adjacent spans don't overlap with exclusive ends. If the end - 1 conversion were dropped,
    nervaluate would see them as overlapping and count a lenient match."""
    gold = [(15, 21, "NAME")]
    adjacent = [(21, 27, "NAME")]
    assert nervaluate_counts([gold], [adjacent], ["NAME"])["NAME"]["ent_type"]["correct"] == 0
    rec = make_record(entities=[(15, 21, "NAME", "Rajesh")])
    assert score([rec], {"d000001": [pred(21, 27, "NAME")]}, system="B").cells[("NAME", "en")].lenient.tp_gold == 0


def test_mismatch_one_prediction_covering_two_golds() -> None:
    """Ours counts both golds as found (leak view); nervaluate pairs one-to-one and finds one."""
    text = "Rajesh Kumar Sunita"
    rec = make_record(text=text, entities=[(0, 12, "NAME", "Rajesh Kumar"), (13, 19, "NAME", "Sunita")])
    ours = score([rec], {"d000001": [pred(0, 19, "NAME", text=text)]}, system="B").cells[("NAME", "en")]
    nerv = nervaluate_counts([[(0, 12, "NAME"), (13, 19, "NAME")]], [[(0, 19, "NAME")]], ["NAME"])
    assert ours.lenient.tp_gold == 2
    assert nerv["NAME"]["ent_type"]["correct"] == 1


def test_mismatch_greedy_strict_order() -> None:
    """nervaluate lets an earlier overlapping prediction consume the gold span, so a later exact
    prediction is spurious. Ours counts the exact match."""
    preds = [(15, 21, "NAME"), (15, 27, "NAME")]
    nerv = nervaluate_counts([[(15, 27, "NAME")]], [preds], ["NAME"])
    rec = make_record(entities=[(15, 27, "NAME", "Rajesh Kumar")])
    ours = score([rec], {"d000001": [pred(s, e, t) for s, e, t in preds]}, system="B").cells[("NAME", "en")]
    assert nerv["NAME"]["strict"]["correct"] == 0
    assert ours.strict.tp_gold == 1
