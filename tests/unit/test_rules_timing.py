"""The rule patterns and the leftover scan stay fast on text built to make them slow.

A detector that takes seconds on one crafted message is a way to stall the pipeline it sits in. Before
the rewrite "passport" followed by 140 spaces took about a second and "policy" or "claim" followed by
1,000 spaces several seconds. The limits here are generous (they hold on a slow CI machine); a pattern
that goes quadratic again misses them by a wide margin, not by a little.

Each input is run in a separate process with a hard timeout, so a pattern that does go wrong fails this
test instead of hanging the whole run.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from privacy_gateway.engine import hold, rules

ROOT = Path(__file__).resolve().parents[2]
SPACES = 20_000

CUE_PATTERNS = {
    "passport": "US_PASSPORT_CUE_RE",
    "card ending": "CARD_TAIL_RE",
    "policy": "POLICY_CUE_RE",
    "claim": "CLAIM_CUE_RE",
}

# 20,000 characters each, built from made-up fragments: long runs with no usable "@", cue words with no
# number after them, closing words with no signature, separators with no words between them.
ADVERSARIAL = {
    "letters": "a" * 20_000,
    "dotted letters": "a." * 10_000,
    "at signs": "a@" * 10_000,
    "dotted run before one at sign": "a." * 9_999 + "@x",
    "closing words": "regards\n" * 2_500,
    "address cues": "address is " * 1_818 + "xx",
    "spaces": " " * 20_000,
    "digits": "1" * 20_000,
    "spaced digits": "1 " * 10_000,
    "postcodes": "12345 " * 3_333 + "xx",
    "hyphenated": "x-" * 10_000,
    "initials": "A. " * 6_666 + "xx",
    "salutations": "dear " * 4_000,
    "titles": "Mr " * 6_666 + "xx",
    "policy then spaces": "policy" + " " * 19_994,
    "claim then spaces": "claim no" + " " * 19_992,
    "card tails": "card ending " * 1_666 + "xxxxxxxx",
    "account cues": "account " * 2_500,
    "account numbers": "account 12345678 98450 12763 " * 689 + "x" * 19,
    "line breaks": "\n" * 20_000,
    "closing then line breaks": "regards" + "\n" * 19_993,
    "phone prefix": "+49 " + "1 " * 9_998,
    "commas": ", " * 10_000,
    "placeholders": "[NAME_1] " * 2_222 + "xx",
}


def _timed(code: str, limit: float) -> float:
    """Run `code` in a fresh interpreter; return the seconds it reports. Fails if it runs past the limit."""
    try:
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=limit + 20)
    except subprocess.TimeoutExpired:
        pytest.fail(f"did not finish within {limit + 20:.0f} s")
    assert out.returncode == 0, out.stderr[-1500:]
    return float(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("cue", sorted(CUE_PATTERNS))
def test_cue_followed_by_20000_spaces_is_rejected_quickly(cue: str) -> None:
    code = (
        "import time\n"
        "from privacy_gateway.engine import rules\n"
        f"text = {cue!r} + ' ' * {SPACES} + '!'\n"
        "t0 = time.perf_counter()\n"
        f"found = list(rules.{CUE_PATTERNS[cue]}.finditer(text))\n"
        "took = time.perf_counter() - t0\n"
        "assert not found\n"
        "print(took)\n"
    )
    assert _timed(code, 0.5) < 0.5


def test_cue_followed_by_spaces_still_matches_the_number_after_them() -> None:
    gap = " " * 2_000
    assert rules.US_PASSPORT_CUE_RE.search(f"passport no{gap}A12345678").group(1) == "A12345678"  # type: ignore[union-attr]
    assert rules.CARD_TAIL_RE.search(f"card{gap}ending in{gap}4521").group(1) == "4521"  # type: ignore[union-attr]
    assert rules.POLICY_CUE_RE.search(f"policy number{gap}:{gap}POL-IN-2024-0081234").group(1) == "POL-IN-2024-0081234"  # type: ignore[union-attr]
    assert rules.CLAIM_CUE_RE.search(f"claim{gap}CLM-2025-004817").group(1) == "CLM-2025-004817"  # type: ignore[union-attr]


def test_detect_ids_on_passport_and_300_spaces_returns_quickly() -> None:
    code = (
        "import time\n"
        "from privacy_gateway.engine import rules\n"
        "text = 'passport' + ' ' * 300\n"
        "t0 = time.perf_counter()\n"
        "rules.detect_ids(text)\n"
        "print(time.perf_counter() - t0)\n"
    )
    assert _timed(code, 0.5) < 0.5


def test_adversarial_inputs_are_20000_characters() -> None:
    assert {len(text) for text in ADVERSARIAL.values()} == {20_000}


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_adversarial_input_finishes_in_under_two_seconds(name: str) -> None:
    """All rules, then the leftover scan under both profiles, on one 20,000-character input."""
    code = (
        "import sys, time\n"
        "from privacy_gateway.engine import hold, rules\n"
        "from tests.unit.test_rules_timing import ADVERSARIAL\n"
        f"text = ADVERSARIAL[{name!r}]\n"
        "t0 = time.perf_counter()\n"
        "rules.detect(text, 'en')\n"
        "hold.leftover_scan(text)\n"
        "hold.leftover_scan(text, profile='chat')\n"
        "print(time.perf_counter() - t0)\n"
    )
    assert _timed(code, 2.0) < 2.0


def test_short_inputs_are_not_slower_than_a_millisecond_scale() -> None:
    # the rewritten scans must not cost ordinary prompts anything noticeable
    text = "Please update my address to 12 MG Road, Pune 411001 and call 98450 12763. Regards,\nAsha Rao"
    t0 = time.perf_counter()
    for _ in range(50):
        rules.detect(text, "en")
        hold.leftover_scan(text)
    assert (time.perf_counter() - t0) / 50 < 0.05
