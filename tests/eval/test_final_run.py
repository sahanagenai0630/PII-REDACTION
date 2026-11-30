"""scripts/final_run.py must refuse to start the single test run unless every precondition holds."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load():  # scripts/ is not a package
    spec = importlib.util.spec_from_file_location("final_run", ROOT / "scripts" / "final_run.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_refuses_without_the_g3_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    fr = _load()
    monkeypatch.delenv("ALLOW_TEST_SPLIT", raising=False)
    assert any("ALLOW_TEST_SPLIT" in p for p in fr.preconditions())


def test_refuses_while_g2_is_not_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    fr = _load()
    monkeypatch.setenv("ALLOW_TEST_SPLIT", "G3")
    monkeypatch.setattr(fr, "gate_status", lambda gate: "todo")
    assert any("G2" in p for p in fr.preconditions())


def test_refuses_a_second_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fr = _load()
    monkeypatch.setattr(fr, "OUT", tmp_path)  # pretend docs/results/test/ already exists
    assert any("already exists" in p for p in fr.preconditions())


def test_check_mode_never_runs_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    fr = _load()
    monkeypatch.setattr(fr, "preconditions", lambda: ["not ready"])
    monkeypatch.setattr(fr, "step", lambda *a: pytest.fail("a step ran"))
    monkeypatch.setattr("sys.argv", ["final_run.py"])
    assert fr.main() == 1
