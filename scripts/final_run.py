"""G3: the single final run on the sealed test split, for systems A, B, C and D. Run it ONCE.

    ALLOW_TEST_SPLIT=G3 python scripts/final_run.py            (PowerShell: $env:ALLOW_TEST_SPLIT="G3"; python scripts/final_run.py)
    python scripts/final_run.py --check                          only check the preconditions, touch nothing

Refuses to start unless every precondition holds, so a half-ready run can't use up the one test run:
- ALLOW_TEST_SPLIT=G3 is set and TRACKER.md shows G2 as "passed" (eval/guard.py, hard rule 2);
- the working tree is clean, so the results are tied to one committed version of the code and thresholds;
- configs/thresholds.yaml is no longer marked "proposed" (pass marks and thresholds frozen at G2);
- no final run exists yet (docs/results/test/ or runs/test/);
- the local LLM (Ollama) answers, because system D fails closed without it and its numbers would be wrong.

Then, in order: predictions and summary (evaluation.run), the full report with intervals (eval.report),
the privacy run (eval.privacy_run) and the review curves (eval.review_curve), all into docs/results/test/.
docs/results/test/RUN_INFO.json records the commit, start and end time and the thresholds file hash.
Counts and metrics only: no letter text is printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.guard import gate_status, split_unlocked  # noqa: E402

OUT = ROOT / "docs" / "results" / "test"
RUNS = ROOT / "runs" / "test"
THRESHOLDS = ROOT / "configs" / "thresholds.yaml"
SYSTEMS = ("A", "B", "C", "D")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def preconditions() -> list[str]:
    problems: list[str] = []
    if os.environ.get("ALLOW_TEST_SPLIT") != "G3":
        problems.append("ALLOW_TEST_SPLIT is not set to G3")
    if gate_status("G2") != "passed":
        problems.append(f"G2 in TRACKER.md is {gate_status('G2')!r}, not 'passed' (only a human marks it)")
    if _git("status", "--porcelain"):
        problems.append("the working tree has uncommitted changes: commit first so the results match one code version")
    status_line = next(
        (ln for ln in THRESHOLDS.read_text(encoding="utf-8").splitlines() if ln.startswith("status:")), ""
    )
    if "proposed" in status_line:
        problems.append("configs/thresholds.yaml is still 'proposed': freeze it at G2 first")
    if OUT.exists() or RUNS.exists():
        problems.append("a final run already exists (docs/results/test/ or runs/test/): the test split is run once")
    url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    try:
        urllib.request.urlopen(f"{url}/api/tags", timeout=5).read()
    except OSError:
        problems.append(f"Ollama does not answer at {url}: system D needs it")
    return problems


def step(*args: str) -> None:
    print(f"\n==> python {' '.join(args)}", flush=True)
    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTHONIOENCODING": "utf-8",
    }  # Windows consoles
    subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only check the preconditions")
    args = ap.parse_args()

    problems = preconditions()
    if problems:
        print("Final run NOT started:")
        for p in problems:
            print(f"  - {p}")
        return 1
    assert split_unlocked()  # belt and braces: the same guard every eval tool uses
    if args.check:
        print("All preconditions hold. Run without --check to make the single final run.")
        return 0

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sha = _git("rev-parse", "HEAD")
    step("-m", "evaluation.run", "--split", "test", "--systems", "".join(SYSTEMS))
    step("-m", "eval.report", "--split", "test", "--systems", ",".join(SYSTEMS))
    step("-m", "eval.privacy_run", "--split", "test", "--systems", ",".join(SYSTEMS))
    for s in SYSTEMS:
        step("-m", "eval.review_curve", "--split", "test", "--system", s)
    OUT.mkdir(parents=True, exist_ok=True)
    info = {
        "gate": "G3",
        "systems": list(SYSTEMS),
        "git_sha": sha,
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "thresholds_sha256": hashlib.sha256(THRESHOLDS.read_bytes()).hexdigest(),
        "test_split_sha256": (ROOT / "data" / "splits" / "test.sha256").read_text(encoding="utf-8").split()[0],
    }
    (OUT / "RUN_INFO.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    print(f"\nFinal run done. Results in {OUT.relative_to(ROOT)}. No tuning from here on (hard rule 3).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
