"""Test-split guard (docs/project_brief.md hard rule 2).

The test split is sealed until gate G3. Every dataset loader in eval/ goes
through this module. The test split is refused unless BOTH:

- the environment variable ALLOW_TEST_SPLIT is exactly "G3", and
- TRACKER.md's Gates table shows G2 with status "passed".

Three layers, so a slip in one is caught by the next:

1. assert_split_allowed(name): the split name "test".
2. assert_path_allowed(path): any file named test.* inside a splits/ folder.
3. load_records(): any record whose own "split" field is "test", whatever the file is called.

Error messages name the split, the path and the reason. They never contain letter text or values.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from pydantic import ValidationError

from privacy_gateway.contracts.dataset import DatasetRecord, Split

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRACKER = REPO_ROOT / "TRACKER.md"
DEFAULT_SPLITS_DIR = REPO_ROOT / "data" / "splits"
ENV_VAR = "ALLOW_TEST_SPLIT"
ENV_VALUE = "G3"


class SealedSplitError(PermissionError):
    """Raised when something tries to use the test split before G3."""


class DatasetLoadError(ValueError):
    """A dataset file could not be read. The message never contains letter text or values."""


def gate_status(gate: str, tracker_path: Path | None = None) -> str | None:
    """Status column of a gate row in TRACKER.md's Gates table, or None if the row is missing.

    Rows look like: | G2 | 2026-11-30 | condition | status | notes |
    """
    path = tracker_path or DEFAULT_TRACKER
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and cells and cells[0] == gate:
            return cells[3] if len(cells) > 3 else None
    return None


def split_unlocked(tracker_path: Path | None = None, env: Mapping[str, str] | None = None) -> bool:
    """True only when ALLOW_TEST_SPLIT=G3 is set AND G2 is marked passed in TRACKER.md."""
    environ = os.environ if env is None else env
    if environ.get(ENV_VAR) != ENV_VALUE:
        return False
    return gate_status("G2", tracker_path) == "passed"


def _refuse(what: str, tracker_path: Path | None, env: Mapping[str, str] | None) -> None:
    environ = os.environ if env is None else env
    if environ.get(ENV_VAR) != ENV_VALUE:
        reason = f"{ENV_VAR} is not set to {ENV_VALUE}"
    else:
        status = gate_status("G2", tracker_path)
        reason = f"G2 status in TRACKER.md is {status!r}, not 'passed'"
    raise SealedSplitError(
        f"{what}: the test split is sealed until G3 ({reason}). Tune and score on dev only (docs/project_brief.md hard rule 2)."
    )


def assert_split_allowed(name: str, *, tracker_path: Path | None = None, env: Mapping[str, str] | None = None) -> None:
    """Raise SealedSplitError if `name` is the test split and the test split is still sealed."""
    if name.strip().lower() == Split.TEST.value and not split_unlocked(tracker_path, env):
        _refuse("refused split 'test'", tracker_path, env)


def is_test_split_path(path: Path) -> bool:
    """True for data/splits/test.* (any extension, e.g. test.jsonl or test.sha256), however it is spelt."""
    p = Path(path).resolve()
    return p.name.lower().startswith("test.") and p.parent.name.lower() == "splits"


def assert_path_allowed(path: Path, *, tracker_path: Path | None = None, env: Mapping[str, str] | None = None) -> None:
    """Raise SealedSplitError if `path` is a test-split file and the test split is still sealed."""
    if is_test_split_path(path) and not split_unlocked(tracker_path, env):
        _refuse(f"refused path {Path(path).name}", tracker_path, env)


def load_records(
    path: Path, *, tracker_path: Path | None = None, env: Mapping[str, str] | None = None
) -> list[DatasetRecord]:
    """Read a dataset JSONL file through the guard. Also refuses any record whose split is 'test'."""
    path = Path(path)
    assert_path_allowed(path, tracker_path=tracker_path, env=env)
    records: list[DatasetRecord] = []
    with path.open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                raise DatasetLoadError(f"{path.name} line {lineno}: not valid JSON") from None
            # check the split field before full validation, so a test record is refused even if malformed
            if isinstance(raw, dict) and str(raw.get("split", "")).lower() == Split.TEST.value:
                assert_split_allowed(Split.TEST.value, tracker_path=tracker_path, env=env)
            try:
                records.append(DatasetRecord.model_validate(raw))
            except ValidationError as err:
                raise DatasetLoadError(f"{path.name} line {lineno}: {safe_errors(err)}") from None
    return records


def load_split(
    name: str,
    *,
    splits_dir: Path | None = None,
    tracker_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> list[DatasetRecord]:
    """Load data/splits/<name>.jsonl through the guard."""
    assert_split_allowed(name, tracker_path=tracker_path, env=env)
    path = (splits_dir or DEFAULT_SPLITS_DIR) / f"{name}.jsonl"
    return load_records(path, tracker_path=tracker_path, env=env)


def safe_errors(err: ValidationError) -> str:
    """Field locations and error types only: pydantic's own messages can include the input value."""
    parts = [f"{'.'.join(str(x) for x in e['loc']) or '<record>'} ({e['type']})" for e in err.errors()]
    return "; ".join(parts[:5]) + (f"; and {len(parts) - 5} more" if len(parts) > 5 else "")
