"""Dataset card counts and label review tool. Every value is synthetic."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from privacy_gateway.contracts.dataset import DatasetRecord
from eval import dataset_stats, label_review
from eval.guard import SealedSplitError
from tests.eval.conftest import LETTER_ENTITIES, VALUES, make_record


def _pool(n: int, langs: tuple[str, ...] = ("en", "hi-Latn", "de"), split: str = "dev") -> list[DatasetRecord]:
    return [make_record(f"d{i:06d}", lang=langs[i % len(langs)], split=split) for i in range(n)]


def _write_split(tmp_path: Path, name: str, records: list[DatasetRecord]) -> Path:
    d = tmp_path / "splits"
    d.mkdir(exist_ok=True)
    (d / f"{name}.jsonl").write_text("\n".join(r.model_dump_json() for r in records) + "\n", encoding="utf-8")
    return d


# ---- dataset stats ------------------------------------------------------------------------


def test_stats_counts_per_split_language_and_type() -> None:
    recs = _pool(6) + _pool(3, split="train")
    s = dataset_stats.collect(recs)
    assert s.n_letters == 9
    assert s.letters[("dev", "en")] == 2 and s.letters[("train", "en")] == 1
    assert s.entities[("NAME", "en")] == 3 * len([e for e in LETTER_ENTITIES if e[2] == "NAME"])
    md = dataset_stats.to_markdown(s, ["train", "dev"])
    assert "| PAN | must |" in md and "(fewer than 50)" in md
    for v in VALUES:
        assert v not in md


def test_stats_cli_refuses_test_split(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert dataset_stats.main(["--splits", "dev,test", "--splits-dir", str(tmp_path)]) == 2
    assert "sealed" in capsys.readouterr().err.lower()


def test_stats_cli_reads_test_counts_from_manifest_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    d = _write_split(tmp_path, "dev", _pool(3))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"test": {"n_letters": 300, "sha256": "abc"}}), encoding="utf-8")
    assert dataset_stats.main(["--splits", "dev", "--splits-dir", str(d), "--manifest", str(manifest)]) == 0
    out = capsys.readouterr().out
    assert '"n_letters": 300' in out and "test file was not opened" in out


# ---- label review -------------------------------------------------------------------------


def test_sample_is_deterministic_stratified_and_sized() -> None:
    pool = _pool(300)
    a = label_review.sample(pool, 200, seed=7)
    b = label_review.sample(pool, 200, seed=7)
    assert [r.doc_id for r in a] == [r.doc_id for r in b]
    assert len(a) == 200 and len({r.doc_id for r in a}) == 200
    langs = {lang: sum(r.lang.value == lang for r in a) for lang in ("en", "hi-Latn", "de")}
    assert all(60 <= n <= 70 for n in langs.values())


def test_sample_keeps_rare_languages() -> None:
    pool = _pool(299, langs=("en",)) + [make_record("d900000", lang="hi")]
    assert any(r.lang.value == "hi" for r in label_review.sample(pool, 50))


def test_sample_refuses_test_split(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert label_review.main(["sample", "--splits", "train,test", "--splits-dir", str(tmp_path)]) == 2
    assert "sealed" in capsys.readouterr().err.lower()
    assert not (tmp_path / "label_review").exists()


def test_sample_refuses_test_records_hidden_in_another_file(tmp_path: Path) -> None:
    d = _write_split(tmp_path, "train", [make_record("d000001", split="test")])
    with pytest.raises(SealedSplitError):
        label_review.load_split("train", splits_dir=d)


def test_sheet_has_one_row_per_label_and_no_values_in_csv(tmp_path: Path) -> None:
    recs = _pool(4)
    sheet, table = label_review.write_sheet(recs, tmp_path)
    rows = list(csv.DictReader(table.open(encoding="utf-8")))
    assert len(rows) == 4 * len(LETTER_ENTITIES)
    text = table.read_text(encoding="utf-8")
    for v in VALUES:
        assert v not in text
    assert "AKRPK4821M" in sheet.read_text(encoding="utf-8")  # the local reading sheet shows the letter


def _fill(table: Path, verdicts: dict[tuple[str, str], str], extra: list[dict[str, str]] | None = None) -> None:
    rows = list(csv.DictReader(table.open(encoding="utf-8")))
    for r in rows:
        r["verdict"] = verdicts.get((r["doc_id"], r["entity_idx"]), "ok")
    rows += extra or []
    with table.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=label_review.COLUMNS)
        w.writeheader()
        w.writerows(rows)


def test_score_counts_errors_and_missing(tmp_path: Path) -> None:
    _, table = label_review.write_sheet(_pool(2), tmp_path)
    missing = {"doc_id": "d000001", "lang": "hi-Latn", "entity_idx": "missing", "type": "NAME",
               "start": "", "end": "", "verdict": "missing", "correct_type": "", "note": "spouse name"}  # fmt: skip
    _fill(table, {("d000000", "0"): "wrong_span", ("d000001", "5"): "wrong_type"}, [missing])
    md = label_review.summarise(label_review.read_review(table))
    # 14 labels + 1 missing = 15 rows, 3 errors
    assert "**Label error rate: 20.0%**" in md
    assert "Letters with at least one label error: 2 of 2." in md
    assert "d000001 · label missing · NAME · missing · spouse name" in md
    for v in VALUES:
        assert v not in md


def test_score_refuses_unreviewed_rows(tmp_path: Path) -> None:
    _, table = label_review.write_sheet(_pool(1), tmp_path)
    with pytest.raises(label_review.ReviewError):
        label_review.read_review(table)


def test_missing_verdict_needs_missing_index(tmp_path: Path) -> None:
    _, table = label_review.write_sheet(_pool(1), tmp_path)
    _fill(table, {("d000000", "0"): "missing"})
    with pytest.raises(label_review.ReviewError):
        label_review.read_review(table)
