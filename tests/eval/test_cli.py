from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval.score import main
from tests.eval.conftest import LETTER, VALUES, make_record, perfect_preds, pred


def _write(tmp_path: Path, missing_one: bool = False) -> tuple[Path, Path]:
    gold = tmp_path / "gold.jsonl"
    gold.write_text(
        "\n".join(make_record(f"d00000{i}", lang=lang).model_dump_json() for i, lang in [(1, "en"), (2, "hi-Latn")]),
        encoding="utf-8",
    )
    preds = perfect_preds()[:-1] if missing_one else perfect_preds()
    lines = [
        json.dumps({"doc_id": "d000001", "spans": [p.model_dump(mode="json") for p in preds]}),
        json.dumps({"doc_id": "d000002", "spans": [pred(15, 27, "NAME", lang="hi-Latn").model_dump(mode="json")]}),
    ]
    pred_path = tmp_path / "pred.jsonl"
    pred_path.write_text("\n".join(lines), encoding="utf-8")
    return gold, pred_path


def test_cli_prints_counts_never_values(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold, preds = _write(tmp_path, missing_one=True)
    out_json = tmp_path / "runs" / "a.json"
    code = main(["--gold", str(gold), "--pred", str(preds), "--system", "A", "--split", "dev", "--out", str(out_json)])
    out = capsys.readouterr()
    assert code == 0
    assert "NAME" in out.out and "hi-Latn" in out.out and "low n" in out.out
    written = out_json.read_text(encoding="utf-8")
    for text in (out.out, out.err, written):
        for v in VALUES:
            assert v not in text
        assert LETTER[:30] not in text
    report = json.loads(written)
    assert report["system"] == "A" and report["split"] == "dev" and report["n_docs"] == 2


def test_cli_refuses_test_split(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALLOW_TEST_SPLIT", raising=False)
    assert main(["--gold", "test", "--pred", "nowhere.jsonl", "--system", "A"]) == 2
    assert "sealed" in capsys.readouterr().err


def test_cli_split_mismatch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold, preds = _write(tmp_path)
    assert main(["--gold", str(gold), "--pred", str(preds), "--system", "A", "--split", "train"]) == 2
    assert "not in split train" in capsys.readouterr().err


def test_cli_bad_prediction_file_does_not_echo_values(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold, _ = _write(tmp_path)
    bad = tmp_path / "bad.jsonl"
    span = pred(33, 43, "PAN").model_dump(mode="json") | {"end": 44}  # text length no longer matches
    bad.write_text(json.dumps({"doc_id": "d000001", "spans": [span]}), encoding="utf-8")
    assert main(["--gold", str(gold), "--pred", str(bad), "--system", "A"]) == 2
    err = capsys.readouterr().err
    assert "line 1" in err and "AKRPK4821M" not in err
