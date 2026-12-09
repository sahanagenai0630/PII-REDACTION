"""How often ordinary chat traffic is held, under both profiles, pinned to the measured numbers.

Sixty made-up prompts (tests/usability/prompts.py): 40 with no personal data, 20 with. The numbers below
were measured with tests/usability/measure.py and are the ones printed in docs/component/chat-profile.md;
a change to the detector or the hold rules that moves them fails here and the document must be updated
with it.

Two things are checked for each detector and profile:
- the exact prompts that are held (a hold on a clean prompt is a false alarm, and its cost is a prompt
  that waits for a person);
- that no listed secret is both readable in the masked text and let through. For the rules detector
  this covers the structured values; names without a cue word are its known gap and are pinned
  separately. For the hybrid detector it covers every listed value.

The hybrid checks need the model pack and run in a separate process; they are skipped without it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.usability import measure
from tests.usability.prompts import ALL, CLEAN, PERSONAL

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
needs_pack = pytest.mark.skipif(not (PACK / "manifest.json").is_file(), reason="model pack not built")

DATES_AND_REFERENCES = ["c05", "c06", "c07", "c08", "c09", "c10", "c23", "c30", "c37"]  # what "chat" stops holding
BARE_NUMBERS = ["c31", "c32"]  # a bare run of 8 or more digits: held under both profiles

# Measured on 2026-12-07 (see docs/component/chat-profile.md for the machine).
EXPECTED: dict[str, dict[str, dict[str, list[str]]]] = {
    "rules": {
        "letters": {
            "clean_held": sorted(["c01", *DATES_AND_REFERENCES, *BARE_NUMBERS]),
            "clean_masked": [],
            "personal_held": ["p07", "p11", "p17", "p20"],
            "secret_passed_visible": [],
            # the rules detector finds a name only after a cue word; these prompts have none
            "name_passed_visible": ["p01", "p03", "p05", "p10", "p13", "p18", "p19"],
        },
        "chat": {
            "clean_held": BARE_NUMBERS,
            "clean_masked": [],
            "personal_held": ["p20"],
            "secret_passed_visible": [],
            # p17 joins the list: under "letters" its timestamp held it, by accident rather than design
            "name_passed_visible": ["p01", "p03", "p05", "p10", "p13", "p17", "p18", "p19"],
        },
    },
    "hybrid": {
        "letters": {
            "clean_held": sorted(["c01", *DATES_AND_REFERENCES, *BARE_NUMBERS, "c16", "c17", "c22"]),
            "clean_masked": ["c13", "c15", "c16", "c17", "c18", "c22", "c27", "c28", "c34", "c35", "c37"],
            "personal_held": ["p07", "p11", "p20"],
            "secret_passed_visible": [],
            "name_passed_visible": [],
        },
        "chat": {
            "clean_held": sorted([*BARE_NUMBERS, "c17", "c22"]),
            "clean_masked": ["c13", "c17", "c18", "c22", "c27", "c35", "c37"],
            "personal_held": ["p11", "p20"],
            "secret_passed_visible": [],
            "name_passed_visible": [],
        },
    },
}
# The same, as the counts the document prints: clean prompts held out of 40, personal held out of 20.
EXPECTED_COUNTS = {
    ("rules", "letters"): (12, 4),
    ("rules", "chat"): (2, 1),
    ("hybrid", "letters"): (15, 3),
    ("hybrid", "chat"): (4, 2),
}


def test_the_set_has_forty_clean_and_twenty_personal_prompts() -> None:
    assert len(CLEAN) == 40 and len(PERSONAL) == 20
    assert len({p.id for p in ALL}) == 60
    assert not any(p.personal for p in CLEAN)
    for p in PERSONAL:
        assert p.personal
        assert all(value in p.text for value in (*p.secrets, *p.names)), p.id  # every listed value is in the text


def test_the_expected_counts_match_the_expected_prompt_lists() -> None:
    for (detector, profile), (clean, personal) in EXPECTED_COUNTS.items():
        want = EXPECTED[detector][profile]
        assert (len(want["clean_held"]), len(want["personal_held"])) == (clean, personal)


def test_the_document_carries_the_measured_numbers() -> None:
    doc = (ROOT / "docs" / "component" / "chat-profile.md").read_text(encoding="utf-8")
    for (detector, profile), (clean, personal) in EXPECTED_COUNTS.items():
        row = f"| {detector} | {profile} | {clean} of 40 | {personal} of 20 |"
        assert row in doc, row


@pytest.mark.parametrize("profile", ["letters", "chat"])
def test_rules_detector_holds_exactly_the_measured_prompts(profile: str) -> None:
    got = measure.summary(measure.run("rules", profile))
    assert got == EXPECTED["rules"][profile]


@pytest.mark.parametrize("profile", ["letters", "chat"])
def test_rules_detector_never_passes_a_visible_structured_secret(profile: str) -> None:
    for outcome in measure.run("rules", profile):
        assert not (outcome.visible_secrets and not outcome.held), outcome.id


def test_chat_profile_only_releases_dates_and_prefixed_references_for_rules() -> None:
    letters = measure.summary(measure.run("rules", "letters"))["clean_held"]
    chat = measure.summary(measure.run("rules", "chat"))["clean_held"]
    assert isinstance(letters, list) and isinstance(chat, list)
    # c01 is the one-line English prompt the letters language guess takes for Hinglish ("haiku")
    assert sorted(set(letters) - set(chat)) == sorted(["c01", *DATES_AND_REFERENCES])
    assert set(chat) <= set(letters)  # the chat profile never holds a clean prompt that letters lets through


@pytest.fixture(scope="module")
def hybrid() -> dict[str, dict[str, object]]:
    env = {**os.environ, "PII_MODEL_PACK": str(PACK), "HF_HUB_OFFLINE": "1"}
    env.pop("PG_MODEL_BACKEND", None)
    env.pop("PII_MODEL_BACKEND", None)
    out = subprocess.run(
        [sys.executable, "-m", "tests.usability.measure", "hybrid", "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
        env=env,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    result: dict[str, dict[str, object]] = json.loads(out.stdout.strip().splitlines()[-1])["hybrid"]
    return result


@needs_pack
@pytest.mark.parametrize("profile", ["letters", "chat"])
def test_hybrid_detector_holds_exactly_the_measured_prompts(profile: str, hybrid: dict[str, dict[str, object]]) -> None:
    got = {k: v for k, v in hybrid[profile].items() if k != "outcomes"}  # type: ignore[attr-defined]
    assert got == EXPECTED["hybrid"][profile]


@needs_pack
@pytest.mark.parametrize("profile", ["letters", "chat"])
def test_hybrid_detector_never_passes_a_visible_secret_or_name(
    profile: str, hybrid: dict[str, dict[str, object]]
) -> None:
    for outcome in hybrid[profile]["outcomes"]:  # type: ignore[index]
        visible = outcome["visible_secrets"] + outcome["visible_names"]
        assert not (visible and not outcome["held"]), outcome["id"]
