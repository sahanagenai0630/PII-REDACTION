"""Privacy run (docs/project_brief.md 9): what would actually leave the network on the redacted path.

    python -m eval.privacy_run --split dev [--systems A,B,C,D]

For every letter, from the saved predictions (runs/<split>/<SYSTEM>.jsonl, the exact pipeline output):
1. redact it with the real tokeniser;
2. apply the real hold logic: a held letter is never sent;
3. build the real outgoing prompt and run the real outbound check: a blocked prompt is never sent;
4. otherwise the prompt would leave. Every must-mask gold value of that letter is a canary: it reached
   the LLM if none of its characters were masked, and is partly visible if only some were. Each
   occurrence is checked on its own, character by character (spaces ignored).

Until 1 Dec this searched the prompt for each value's text instead. That over-counted: a name written
three times with one copy left visible counted three times, and short values such as "4521" matched other
numbers. On the final test split it gave 60 for the hybrid where the careful count gives 51.

Reports, per system: letters sent, held, blocked, and "personal values observed outbound" (letters
and values). Anything above 0 is a leak that would have reached the LLM. Counts and types only:
never letter text or values. The test split is refused before G3.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass
from privacy_gateway.contracts.span import Span
from eval.guard import SealedSplitError, load_split
from eval.score import load_predictions
from privacy_gateway.engine import llm
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.tokenise import redact


@dataclass
class Outcome:
    system: str
    letters: int = 0
    held: int = 0
    blocked: int = 0
    sent: int = 0
    sent_with_leak: int = 0
    values_outbound: int = 0
    partly_visible: int = 0  # must-mask values with some characters unmasked, but not the whole value
    by_type: Counter[str] = field(default_factory=Counter)
    blocked_types: Counter[str] = field(default_factory=Counter)


def _visibility(rec: DatasetRecord, spans: Sequence[Span]) -> tuple[list[str], int]:
    """Must-mask gold values left fully visible (their types) and the number left partly visible."""
    covered = [False] * len(rec.text)
    for s in spans:
        for i in range(max(0, s.start), min(s.end, len(rec.text))):
            covered[i] = True
    full: list[str] = []
    partly = 0
    for g in rec.entities:
        if ENTITY_CLASS[g.type] is not EntityClass.MUST:
            continue
        chars = [i for i in range(g.start, g.end) if not rec.text[i].isspace()]
        shown = [i for i in chars if not covered[i]]
        if chars and len(shown) == len(chars):
            full.append(g.type.value)
        elif shown:
            partly += 1
    return full, partly


def run_system(system: str, gold: Sequence[DatasetRecord], preds: dict[str, list[Span]]) -> Outcome:
    out = Outcome(system)
    for rec in gold:
        out.letters += 1
        spans = preds.get(rec.doc_id, [])
        red = redact(rec.text, spans)
        if decide(spans, red.redacted_text, rec.lang).held:
            out.held += 1
            continue
        prompt = llm.build_prompt("draft_reply", red.redacted_text)
        try:
            llm.egress_guard(prompt)
        except llm.EgressBlocked as e:
            out.blocked += 1
            out.blocked_types.update(e.types)
            continue
        out.sent += 1
        leaked, partly = _visibility(rec, spans)
        out.partly_visible += partly
        if leaked:
            out.sent_with_leak += 1
            out.values_outbound += len(leaked)
            out.by_type.update(leaked)
    return out


def to_markdown(rows: Sequence[Outcome], split: str) -> str:
    lines = [
        f"# Privacy run: {split} split, redacted path",
        "",
        "Every must-mask gold value is treated as a canary. A letter is sent only if the hold logic passes it "
        "and the outbound check does not block it. Synthetic data only.",
        "",
        "| system | letters | held for review | blocked at the boundary | sent | sent with a personal value | personal values observed outbound | values partly visible |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r.system} | {r.letters} | {r.held} | {r.blocked} | {r.sent} | {r.sent_with_leak} | **{r.values_outbound}** "
            f"| {r.partly_visible} |"
        )
    lines += ["", "Types seen outbound (sent letters only):", ""]
    for r in rows:
        types = ", ".join(f"{t} {n}" for t, n in r.by_type.most_common()) or "none"
        lines.append(f"- {r.system}: {types}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="what would leave the network on the redacted path")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--systems", default="A,B,C,D")
    ap.add_argument("--pred-dir", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    try:
        gold = load_split(args.split)
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    pred_dir = args.pred_dir or Path("runs") / args.split
    rows = []
    for system in [s.strip() for s in args.systems.split(",") if s.strip()]:
        path = pred_dir / f"{system}.jsonl"
        if not path.exists():
            print(f"skip {system}: no predictions at {path}", file=sys.stderr)
            continue
        rows.append(run_system(system, gold, load_predictions(path)))
    out = args.out or Path("docs/results") / args.split
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(rows, args.split)
    (out / "privacy_run.md").write_text(md, encoding="utf-8")
    payload = [asdict(r) | {"by_type": dict(r.by_type), "blocked_types": dict(r.blocked_types)} for r in rows]
    (out / "privacy_run.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
