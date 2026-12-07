"""Scorer v2: letter-level bootstrap, paired deltas, pass-mark groups and the report. Every value is synthetic."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass, EntityType
from privacy_gateway.contracts.span import Span
from eval import report, score
from eval.bootstrap import GROUPS, Bootstrap, group_key, resample_weights, tabulate
from eval.score import ALL
from tests.eval.conftest import LETTER_ENTITIES, VALUES, make_record, perfect_preds, pred

NAMES = [(s, e, t) for s, e, t, _ in LETTER_ENTITIES if t == "NAME"]
IDS = [(s, e, t) for s, e, t, _ in LETTER_ENTITIES if t != "NAME"]


def _pool(n: int, langs: tuple[str, ...] = ("en", "hi-Latn", "hi")) -> list[DatasetRecord]:
    return [make_record(f"d{i:06d}", lang=langs[i % len(langs)]) for i in range(n)]


def _rules_like(gold: list[DatasetRecord]) -> dict[str, list[Span]]:
    """Finds every structured ID, no names; misses the Aadhaar in every third letter."""
    out = {}
    for i, r in enumerate(gold):
        out[r.doc_id] = [
            pred(s, e, t, lang=r.lang.value, validated=True) for s, e, t in IDS if not (t == "AADHAAR" and i % 3 == 0)
        ]
    return out


def _hybrid_like(gold: list[DatasetRecord]) -> dict[str, list[Span]]:
    """Rules plus names, but misses the second-person name in every other letter."""
    out = _rules_like(gold)
    for i, r in enumerate(gold):
        out[r.doc_id] += [pred(s, e, t, lang=r.lang.value) for s, e, t in NAMES if not (s == 194 and i % 2)]
    return out


# ---- groups and weights -------------------------------------------------------------------


def test_groups_cover_every_must_type_exactly_once() -> None:
    must = {t for t in EntityType if ENTITY_CLASS[t] is EntityClass.MUST}
    listed = [t for ts in GROUPS.values() for t in ts]
    assert sorted(listed) == sorted(must) and len(listed) == len(set(listed))


def test_weights_draw_whole_letters_with_a_fixed_seed() -> None:
    w = resample_weights(40, resamples=200)
    assert w.shape == (200, 40) and (w.sum(axis=1) == 40).all()
    assert (w == resample_weights(40, resamples=200)).all()
    assert not (w == resample_weights(40, resamples=200, seed=1)).all()


# ---- bootstrap ----------------------------------------------------------------------------


def test_point_estimates_equal_the_v1_scorer() -> None:
    gold = _pool(30)
    preds = _hybrid_like(gold)
    v1 = score.score(gold, preds, system="C")
    boot = Bootstrap(tabulate(gold, {"C": preds}), resamples=50)
    for key, cell in v1.cells.items():
        assert boot.cell("C", key, "recall_strict").value == cell.strict.recall
        assert boot.cell("C", key, "precision_lenient").value == cell.lenient.precision
        assert boot.cell("C", key, "char_recall").value == cell.char_recall
    for lang, d in v1.docs.items():
        assert boot.doc("C", lang, "leak_rate").value == d.leak_rate
        assert boot.doc("C", lang, "false_masking_rate").value == d.false_masking_rate


def test_interval_brackets_the_point_estimate_and_is_reproducible() -> None:
    gold = _pool(60)
    t = tabulate(gold, {"A": _rules_like(gold)})
    a, b = Bootstrap(t), Bootstrap(t)
    e = a.cell("A", ("AADHAAR", ALL), "recall_strict")
    assert e.value == pytest.approx(40 / 60)
    assert e.ci.lo is not None and e.ci.hi is not None
    assert e.ci.lo < e.value < e.ci.hi
    assert e.ci == b.cell("A", ("AADHAAR", ALL), "recall_strict").ci


def test_perfect_predictions_give_a_zero_width_interval() -> None:
    gold = _pool(20)
    boot = Bootstrap(tabulate(gold, {"X": {r.doc_id: perfect_preds(r.lang.value) for r in gold}}), resamples=100)
    e = boot.cell("X", (ALL, ALL), "recall_strict")
    assert (e.value, e.ci.lo, e.ci.hi) == (1.0, 1.0, 1.0)
    assert boot.doc("X", ALL, "leak_rate").value == 0.0


def test_resampling_unit_is_the_letter_not_the_entity() -> None:
    # One letter holds all three names and two are found. Any resample either contains that letter
    # (any number of times) or not, so recall is exactly 2/3 in every resample: no spread. An
    # entity-level bootstrap would wrongly give a wide interval here.
    gold = [make_record("d000001"), make_record("d000002", entities=[])]
    found = [pred(s, e, t) for s, e, t in NAMES[:2]]
    boot = Bootstrap(tabulate(gold, {"X": {"d000001": found}}))
    e = boot.cell("X", ("NAME", ALL), "recall_strict")
    assert e.ci.lo == pytest.approx(2 / 3) and e.ci.hi == pytest.approx(2 / 3)


def test_empty_cells_have_no_estimate() -> None:
    gold = _pool(5)
    boot = Bootstrap(tabulate(gold, {"A": {}}), resamples=20)
    assert boot.cell("A", ("IBAN", ALL), "recall_strict").value is None
    assert boot.cell("A", (ALL, ALL), "precision_strict").value is None  # nothing predicted
    assert boot.cell("A", (ALL, ALL), "recall_strict").value == 0.0


def test_group_rows_pool_their_types() -> None:
    gold = _pool(12)
    boot = Bootstrap(tabulate(gold, {"A": _rules_like(gold)}), resamples=20)
    e = boot.cell("A", (group_key("checksum_ids"), ALL), "recall_strict")
    assert (e.num, e.den) == (12 + 8, 24)  # PAN all found, AADHAAR missed in 4 of 12
    other = boot.cell("A", (group_key("other_structured"), ALL), "recall_strict")
    assert (other.num, other.den) == (24, 24)  # ACCOUNT_NO and PHONE_IN


# ---- paired deltas ------------------------------------------------------------------------


def test_identical_systems_have_a_zero_difference() -> None:
    gold = _pool(40)
    p = _hybrid_like(gold)
    boot = Bootstrap(tabulate(gold, {"A": p, "C": p}))
    d = boot.delta("A", "C", ("NAME", ALL), "recall_strict")
    assert d.value == 0.0 and (d.ci.lo, d.ci.hi) == (0.0, 0.0) and not d.excludes_zero


def test_hybrid_gain_over_rules_is_detected() -> None:
    gold = _pool(40)
    boot = Bootstrap(tabulate(gold, {"A": _rules_like(gold), "C": _hybrid_like(gold)}))
    d = boot.delta("A", "C", ("NAME", ALL), "recall_strict")
    assert d.value == pytest.approx(100 / 120)  # 3 names per letter, 20 of 40 letters miss one
    assert d.excludes_zero and d.ci.lo is not None and d.ci.lo > 0.5


def test_a_noisy_difference_does_not_exclude_zero() -> None:
    gold = _pool(10)
    a = {r.doc_id: [pred(15, 27, "NAME", lang=r.lang.value)] for i, r in enumerate(gold) if i % 2}
    c = {r.doc_id: [pred(15, 27, "NAME", lang=r.lang.value)] for i, r in enumerate(gold) if i in (0, 1, 2, 3, 5)}
    boot = Bootstrap(tabulate(gold, {"A": a, "C": c}))
    d = boot.delta("A", "C", ("NAME", ALL), "recall_strict")
    assert d.value == 0.0 and not d.excludes_zero


# ---- report -------------------------------------------------------------------------------


def _report(n: int = 30) -> report.Report:
    gold = _pool(n)
    return report.build(gold, {"A": _rules_like(gold), "C": _hybrid_like(gold)}, "dev", missing=["B", "D"])


def test_markdown_has_n_intervals_languages_and_no_values() -> None:
    md = report.to_markdown(_report())
    assert "All data is synthetic" in md
    assert "### hi\n" in md and "### hi-Latn\n" in md  # Hindi and Hinglish separate
    assert "| NAME | 30† |" in md  # n per row, low-confidence mark under 50
    assert "| type | n | A | B | C | D |\n" in md  # only the systems asked for
    assert "| PAN | 30† | 100.0 (100.0–100.0) | not run | 100.0 (100.0–100.0) | not run |\n" in md
    assert "C − A | ADDRESS | strict recall | no data |" in md
    assert "Pass marks: **proposed**" in md
    assert "C − A | NAME | strict recall | +83.3 |" in md
    assert "D − A | NAME | strict recall | not run |" in md
    for v in VALUES:
        assert v not in md


def test_pass_mark_table_checks_both_recalls() -> None:
    md = report.to_markdown(_report(60))
    # system A finds no names: NAME misses on both recalls; PAN found everywhere
    assert "| name | 180 | 92.0 (also 95.0) | 0.0 (0.0–0.0) | **no**; vs 95.0: **no** | 0.0 (0.0–0.0) | **no** |" in md
    assert "| other_structured | 120 | 97.0 | 100.0 (100.0–100.0) | yes |" in md


def test_json_has_every_cell_with_n_and_no_values() -> None:
    data = report.to_json(_report())
    text = json.dumps(data)
    for v in VALUES:
        assert v not in text
    cell = next(c for c in data["cells"] if c["system"] == "C" and c["type"] == "NAME" and c["lang"] == "hi")
    assert cell["n"] == 30 and cell["low_confidence"] is True
    assert set(cell["recall_strict"]) == {"value", "ci", "num", "den"}
    assert data["not_run"] == ["B", "D"] and data["synthetic_only"] is True
    assert data["bootstrap"]["unit"] == "letter"


def test_shape_only_section_counts_unvalidated_masks() -> None:
    gold = _pool(6)
    preds = {r.doc_id: [pred(33, 43, "PAN", lang=r.lang.value, validated=False)] for r in gold}
    md = report.to_markdown(report.build(gold, {"A": preds}, "dev", missing=[]))
    assert "| PAN | all | 6 (100.0%) |" in md


# ---- CLI ----------------------------------------------------------------------------------


def _write(tmp_path: Path, gold: list[DatasetRecord], preds: dict[str, dict[str, list[Span]]]) -> tuple[Path, Path]:
    gold_path = tmp_path / "dev.jsonl"
    gold_path.write_text("\n".join(r.model_dump_json() for r in gold) + "\n", encoding="utf-8")
    pred_dir = tmp_path / "runs"
    pred_dir.mkdir()
    for system, p in preds.items():
        lines = [
            json.dumps({"doc_id": d, "spans": [s.model_dump(mode="json") for s in spans]}) for d, spans in p.items()
        ]
        (pred_dir / f"{system}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return gold_path, pred_dir


def test_cli_writes_markdown_and_json(tmp_path: Path) -> None:
    gold = _pool(9)
    gold_path, pred_dir = _write(tmp_path, gold, {"A": _rules_like(gold), "C": _hybrid_like(gold)})
    out = tmp_path / "results"
    args = ["--split", "dev", "--gold", str(gold_path), "--pred-dir", str(pred_dir), "--out", str(out)]
    assert report.main(args) == 0
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Not run: B, D, BLLM." in md
    assert json.loads((out / "report.json").read_text(encoding="utf-8"))["n_docs"] == 9


def test_cli_refuses_the_test_split(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert report.main(["--split", "test", "--pred-dir", str(tmp_path), "--out", str(tmp_path / "o")]) == 2
    assert "sealed" in capsys.readouterr().err.lower()
    assert not (tmp_path / "o").exists()


def test_cli_needs_at_least_one_prediction_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold_path, pred_dir = _write(tmp_path, _pool(3), {})
    assert report.main(["--split", "dev", "--gold", str(gold_path), "--pred-dir", str(pred_dir)]) == 2
    assert "no prediction files" in capsys.readouterr().err


def test_cli_rejects_unknown_systems(capsys: pytest.CaptureFixture[str]) -> None:
    assert report.main(["--split", "dev", "--systems", "A,Z"]) == 2
    assert "unknown system" in capsys.readouterr().err


def test_full_dev_sized_run_is_fast_enough() -> None:
    # about the size of the dev split (300 letters), four systems, 1,000 resamples
    gold = _pool(300, langs=("en", "hi", "hi-Latn", "de", "fr", "es"))
    preds = {s: _hybrid_like(gold) for s in ("A", "B", "C", "D")}
    r = report.build(gold, preds, "dev", missing=[])
    assert np.isfinite(r.boot.cell("D", (ALL, ALL), "recall_strict").ci.lo or np.nan)
    assert report.to_markdown(r)
