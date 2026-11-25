from __future__ import annotations

import pytest

from eval.score import ALL, LOW_CONFIDENCE_N, PredictionError, score
from tests.eval.conftest import LETTER, LETTER_ENTITIES, make_record, perfect_preds, pred

# offsets in the sample letter
NAME1 = (15, 27)
PAN = (33, 43)
AADHAAR = (53, 67)
SUNITA = (194, 200)
AMOUNT = LETTER.index("Rs 45,000")


def test_perfect_predictions() -> None:
    rep = score([make_record()], {"d000001": perfect_preds()}, system="C")
    o = rep.overall
    assert (o.n, o.n_pred) == (7, 7)
    assert o.strict.recall == o.strict.precision == o.lenient.recall == o.char_recall == 1.0
    assert rep.docs[ALL].leak_rate == 0.0
    assert rep.docs[ALL].false_masking_rate == 0.0
    assert rep.cells[("NAME", "en")].n == 3


def test_strict_vs_lenient_and_char_recall() -> None:
    preds = [p for p in perfect_preds() if (p.start, p.end) != NAME1] + [pred(15, 22, "NAME")]  # "Rajesh "
    c = score([make_record()], {"d000001": preds}, system="B").cells[("NAME", "en")]
    assert c.strict.tp_gold == 2 and c.strict.recall == pytest.approx(2 / 3)
    assert c.lenient.tp_gold == 3 and c.lenient.recall == 1.0
    assert c.lenient.precision == 1.0 and c.strict.precision == pytest.approx(2 / 3)
    assert (c.covered_chars, c.gold_chars) == (7 + 12 + 6, 12 + 12 + 6)  # 7 of the first name's 12 chars


def test_wrong_type_still_covers_in_char_recall() -> None:
    preds = [p for p in perfect_preds() if (p.start, p.end) != PAN] + [pred(*PAN, "AADHAAR")]
    rep = score([make_record()], {"d000001": preds}, system="A")
    pan = rep.cells[("PAN", "en")]
    assert pan.strict.recall == 0.0 and pan.lenient.recall == 0.0
    assert pan.char_recall == 1.0  # masked with the wrong type: no leak
    assert rep.docs[ALL].leaked == 0
    assert rep.cells[("AADHAAR", "en")].strict.precision == 0.5  # the mistyped span costs AADHAAR precision


def test_document_leak_rate() -> None:
    gold = [make_record("d000001"), make_record("d000002")]
    missing_sunita = [p for p in perfect_preds() if (p.start, p.end) != SUNITA]
    partial_aadhaar = [p for p in perfect_preds() if (p.start, p.end) != AADHAAR] + [pred(53, 66, "AADHAAR")]
    rep = score(gold, {"d000001": missing_sunita, "d000002": partial_aadhaar}, system="C")
    assert rep.docs[ALL].leaked == 2 and rep.docs[ALL].leak_rate == 1.0
    rep = score(gold, {"d000001": missing_sunita, "d000002": perfect_preds()}, system="C")
    assert rep.docs["en"].leak_rate == 0.5


def test_letter_without_predictions_counts_as_nothing_masked() -> None:
    rep = score([make_record()], {}, system="A")
    assert rep.overall.strict.recall == 0.0 and rep.overall.strict.precision is None
    assert rep.docs[ALL].leak_rate == 1.0


def test_false_masking() -> None:
    preds = [*perfect_preds(), pred(AMOUNT, AMOUNT + 9, "ACCOUNT_NO")]
    rep = score([make_record()], {"d000001": preds}, system="A")
    gold_chars = sum(e - s for s, e, _, _ in LETTER_ENTITIES)
    d = rep.docs[ALL]
    assert d.false_masked_chars == 9
    assert d.non_pii_chars == len(LETTER) - gold_chars
    assert d.false_masking_rate == pytest.approx(9 / (len(LETTER) - gold_chars))
    assert d.false_masked_by_pred_type == {"ACCOUNT_NO": 9}
    # a prediction that runs past its gold span only counts the extra characters
    rep = score([make_record()], {"d000001": [*perfect_preds(), pred(33, 45, "PAN")]}, system="A")
    assert rep.docs[ALL].false_masked_chars == 2


def test_org_is_false_masking_but_never_scored() -> None:
    org_at = LETTER.index("Dear Sir")
    ents = [*LETTER_ENTITIES, (org_at, org_at + 4, "ORG", "Dear")]
    rep = score(
        [make_record(entities=ents)], {"d000001": [*perfect_preds(), pred(org_at, org_at + 4, "NAME")]}, system="C"
    )
    assert ("ORG", "en") not in rep.cells
    assert rep.docs[ALL].false_masked_chars == 4  # ORG characters are non-PII
    rep = score(
        [make_record(entities=ents)], {"d000001": [*perfect_preds(), pred(org_at, org_at + 4, "ORG")]}, system="C"
    )
    assert rep.overall.n_pred == 7 and rep.docs[ALL].false_masked_chars == 0  # ORG predictions are ignored


def test_shape_only_counts() -> None:
    preds = [p for p in perfect_preds() if (p.start, p.end) != PAN] + [pred(*PAN, "PAN", validated=False)]
    rep = score([make_record()], {"d000001": preds}, system="A")
    pan = rep.cells[("PAN", "en")]
    assert pan.shape_only == 1 and pan.shape_only_share == 1.0
    assert rep.cells[("NAME", "en")].shape_only == 0
    assert rep.overall.shape_only == 1


def test_duplicate_predictions_are_deduplicated() -> None:
    rep = score([make_record()], {"d000001": [*perfect_preds(), pred(*PAN, "PAN")]}, system="C")
    assert rep.overall.n_pred == 7 and rep.overall.strict.precision == 1.0


def test_low_confidence_flag() -> None:
    rep = score([make_record()], {"d000001": perfect_preds()}, system="C")
    assert all(c.low_confidence for c in rep.cells.values())
    gold = [make_record(f"d{i:06d}") for i in range(1, 18)]  # 17 letters x 3 names = 51
    rep = score(gold, {r.doc_id: perfect_preds() for r in gold}, system="C")
    assert rep.cells[("NAME", "en")].n >= LOW_CONFIDENCE_N and not rep.cells[("NAME", "en")].low_confidence
    assert rep.cells[("PAN", "en")].low_confidence


def test_hindi_and_hinglish_are_separate_rows() -> None:
    gold = [make_record("d000001", lang="hi"), make_record("d000002", lang="hi-Latn")]
    rep = score(gold, {"d000001": perfect_preds("hi"), "d000002": []}, system="C")
    assert rep.cells[("NAME", "hi")].strict.recall == 1.0
    assert rep.cells[("NAME", "hi-Latn")].strict.recall == 0.0
    assert rep.cells[("NAME", ALL)].strict.recall == 0.5
    assert rep.cells[(ALL, "hi")].n == 7 and rep.cells[(ALL, ALL)].n == 14
    assert set(rep.docs) == {"hi", "hi-Latn", ALL}


def test_stretch_types_kept_out_of_the_overall() -> None:
    gst_at = LETTER.index("AKRPK4821M")
    rec = make_record(entities=[(gst_at, gst_at + 10, "GSTIN", "AKRPK4821M")])
    rep = score([rec], {"d000001": [pred(gst_at, gst_at + 10, "GSTIN")]}, system="A")
    assert rep.overall.n == 0 and rep.overall.n_pred == 0
    assert rep.nice_cells[("GSTIN", "en")].strict.recall == 1.0
    assert rep.docs[ALL].leaked == 0


def test_every_overall_comes_with_its_cells() -> None:
    d = score([make_record()], {"d000001": perfect_preds()}, system="C").to_dict()
    keys = {(c["type"], c["lang"]) for c in d["cells"]}
    assert (ALL, ALL) in keys and ("NAME", "en") in keys and ("PAN", ALL) in keys
    assert all("n" in c and "low_confidence" in c for c in d["cells"])


def test_unknown_doc_id_rejected() -> None:
    with pytest.raises(PredictionError, match="not in the gold set"):
        score([make_record()], {"d999999": []}, system="A")


def test_prediction_offsets_checked_without_echoing_values() -> None:
    other = "x" * len(LETTER)
    bad = pred(*PAN, "PAN", text=other)
    with pytest.raises(PredictionError) as err:
        score([make_record()], {"d000001": [bad]}, system="A")
    assert "offsets do not match" in str(err.value) and "AKRPK" not in str(err.value)
