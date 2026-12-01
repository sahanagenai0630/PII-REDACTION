from __future__ import annotations

from pathlib import Path

import pytest

from eval.guard import (
    SealedSplitError,
    assert_path_allowed,
    assert_split_allowed,
    gate_status,
    load_records,
    load_split,
    split_unlocked,
)
from tests.eval.conftest import make_record

UNLOCKED = {"ALLOW_TEST_SPLIT": "G3"}


def _tracker(tmp_path: Path, g2_status: str) -> Path:
    p = tmp_path / "TRACKER.md"
    p.write_text(
        "## Gates\n\n| Gate | Date | Condition | Status | Notes |\n|---|---|---|---|---|\n"
        "| G1 | 2026-11-26 | Dataset frozen | passed | |\n"
        f"| G2 | 2026-11-30 | Pass marks frozen | {g2_status} | |\n",
        encoding="utf-8",
    )
    return p


def _splits(tmp_path: Path) -> Path:
    d = tmp_path / "data" / "splits"
    d.mkdir(parents=True)
    (d / "test.jsonl").write_text(make_record(split="test").model_dump_json() + "\n", encoding="utf-8")
    (d / "dev.jsonl").write_text(make_record(split="dev").model_dump_json() + "\n", encoding="utf-8")
    return d


def test_real_tracker_test_split_still_needs_the_g3_flag() -> None:
    # Until 1 Dec this asserted that G2 was not passed. G2 was passed after the leads' sign-off (decision log),
    # so the guard must now unlock only with ALLOW_TEST_SPLIT=G3, never from the tracker alone.
    assert not split_unlocked(env={})
    assert split_unlocked(env=UNLOCKED) == (gate_status("G2") == "passed")


def test_gate_status_parsing(tmp_path: Path) -> None:
    assert gate_status("G2", _tracker(tmp_path, "todo")) == "todo"
    assert gate_status("G9", _tracker(tmp_path, "todo")) is None
    assert gate_status("G2", tmp_path / "missing.md") is None


def test_refused_when_env_unset(tmp_path: Path) -> None:
    tracker = _tracker(tmp_path, "passed")
    with pytest.raises(SealedSplitError, match="ALLOW_TEST_SPLIT"):
        assert_split_allowed("test", tracker_path=tracker, env={})
    with pytest.raises(SealedSplitError):
        assert_split_allowed("test", tracker_path=tracker, env={"ALLOW_TEST_SPLIT": "yes"})


def test_refused_when_g2_not_passed(tmp_path: Path) -> None:
    with pytest.raises(SealedSplitError, match="G2 status"):
        assert_split_allowed("test", tracker_path=_tracker(tmp_path, "todo"), env=UNLOCKED)


def test_allowed_when_both_conditions_hold(tmp_path: Path) -> None:
    tracker = _tracker(tmp_path, "passed")
    assert_split_allowed("test", tracker_path=tracker, env=UNLOCKED)
    recs = load_split("test", splits_dir=_splits(tmp_path), tracker_path=tracker, env=UNLOCKED)
    assert len(recs) == 1 and recs[0].split.value == "test"


def test_dev_and_train_always_allowed(tmp_path: Path) -> None:
    tracker = _tracker(tmp_path, "todo")
    assert_split_allowed("dev", tracker_path=tracker, env={})
    assert_split_allowed("train", tracker_path=tracker, env={})
    assert len(load_split("dev", splits_dir=_splits(tmp_path), tracker_path=tracker, env={})) == 1


def test_split_name_refused_before_any_file_is_opened(tmp_path: Path) -> None:
    with pytest.raises(SealedSplitError):
        load_split("test", splits_dir=tmp_path / "nowhere", tracker_path=_tracker(tmp_path, "todo"), env={})
    with pytest.raises(SealedSplitError):
        assert_split_allowed(" TEST ", tracker_path=_tracker(tmp_path, "todo"), env={})


def test_test_split_path_refused_directly(tmp_path: Path) -> None:
    tracker = _tracker(tmp_path, "todo")
    splits = _splits(tmp_path)
    for p in (splits / "test.jsonl", splits / "test.sha256", splits / ".." / "splits" / "test.jsonl"):
        with pytest.raises(SealedSplitError):
            assert_path_allowed(p, tracker_path=tracker, env={})
    with pytest.raises(SealedSplitError):
        load_records(splits / "test.jsonl", tracker_path=tracker, env={})


def test_test_records_refused_whatever_the_file_is_called(tmp_path: Path) -> None:
    sneaky = tmp_path / "renamed.jsonl"
    sneaky.write_text(make_record(split="test").model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(SealedSplitError):
        load_records(sneaky, tracker_path=_tracker(tmp_path, "todo"), env={})
