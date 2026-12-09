"""Run the usability prompts through the engine and report what was held and what stayed visible.

Used by tests/usability/test_chat_prompts.py and to produce the table in docs/component/chat-profile.md:

    .venv/bin/python -m tests.usability.measure rules
    PII_MODEL_PACK=models/packs/gliner-multi-pii-v1-fp16 .venv/bin/python -m tests.usability.measure hybrid

Each prompt goes the way a Gateway sends it: guess the language (the letters profile uses guess_lang,
the chat profile guess_lang_chat), detect, replace the spans with placeholders, decide hold or pass.
The output names prompt ids, hold reasons and entity types only, never a value.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass

from privacy_gateway.contracts.span import Lang
from privacy_gateway.engine import detect as detect_mod
from privacy_gateway.engine import hold, tokenise
from tests.usability.prompts import ALL, Prompt

SYSTEMS = {"rules": "A", "hybrid": "C"}


@dataclass(frozen=True)
class Outcome:
    id: str
    personal: bool
    held: bool
    reasons: list[str]
    masked_types: list[str]  # entity types that were replaced, in text order
    visible_secrets: int  # listed structured values still readable in the masked text
    visible_names: int  # listed names and addresses still readable in the masked text


def run_one(prompt: Prompt, detector: str, profile: str) -> Outcome:
    guess = detect_mod.guess_lang if profile == "letters" else detect_mod.guess_lang_chat
    lang = guess(prompt.text)
    spans, _ = detect_mod.detect(prompt.text, SYSTEMS[detector], lang, profile=profile)
    masked = tokenise.redact(prompt.text, spans).redacted_text
    decision = hold.decide(spans, masked, Lang(lang), profile=profile)
    return Outcome(
        id=prompt.id,
        personal=prompt.personal,
        held=decision.held,
        reasons=[r.value for r in decision.reasons],
        masked_types=[s.type.value for s in sorted(spans, key=lambda s: s.start)],
        visible_secrets=sum(value in masked for value in prompt.secrets),
        visible_names=sum(value in masked for value in prompt.names),
    )


def run(detector: str, profile: str) -> list[Outcome]:
    return [run_one(p, detector, profile) for p in ALL]


def summary(outcomes: list[Outcome]) -> dict[str, object]:
    clean = [o for o in outcomes if not o.personal]
    personal = [o for o in outcomes if o.personal]
    return {
        "clean_held": sorted(o.id for o in clean if o.held),
        "clean_masked": sorted(o.id for o in clean if o.masked_types),
        "personal_held": sorted(o.id for o in personal if o.held),
        "secret_passed_visible": sorted(o.id for o in personal if o.visible_secrets and not o.held),
        "name_passed_visible": sorted(o.id for o in personal if o.visible_names and not o.held),
    }


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    detectors = [a for a in argv if a in SYSTEMS] or ["rules"]
    result: dict[str, dict[str, dict[str, object]]] = {}
    for detector in detectors:
        for profile in hold.PROFILES:
            outcomes = run(detector, profile)
            result.setdefault(detector, {})[profile] = {
                **summary(outcomes),
                "outcomes": [asdict(o) for o in outcomes],
            }
    if as_json:
        print(json.dumps(result))
        return 0
    for detector, by_profile in result.items():
        for profile, data in by_profile.items():
            clean_held, personal_held = data["clean_held"], data["personal_held"]
            assert isinstance(clean_held, list) and isinstance(personal_held, list)
            print(
                f"{detector:6s} {profile:7s} clean held {len(clean_held):2d}/40  personal held {len(personal_held):2d}/20"
            )
            for key in ("clean_held", "clean_masked", "personal_held", "secret_passed_visible", "name_passed_visible"):
                print(f"    {key}: {data[key]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
