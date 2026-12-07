"""Review layer: how many letters are held, and how many leaks a reviewer would catch (docs/project_brief.md 9).

    python -m eval.review_curve --split dev [--system C] [--pred-dir runs/dev]

For each uncertain-band setting, from the saved predictions (runs/<split>/<SYSTEM>.jsonl):
- held share: letters the hold logic stops for a human;
- leak rate before review: letters with a must-mask detail not fully covered (the automatic number);
- leak rate after review: leaked letters that were NOT held, assuming a perfect reviewer (gold labels);
- reviews per leak caught: held letters divided by leaked letters among them.

Holding never changes the automatic recall numbers; this is a separate table. The test split goes
through the same guard as everywhere else. Counts only: no letter text, no values.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass
from privacy_gateway.contracts.span import Span
from eval.guard import SealedSplitError, assert_split_allowed, load_split
from eval.score import load_predictions
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.tokenise import redact

# (label, low, high); None disables the uncertain-band reason. docs/project_brief.md 4 starts at 0.50-0.85.
SETTINGS: tuple[tuple[str, float | None, float | None], ...] = (
    ("band 0.50-0.85 (docs/project_brief.md start)", 0.50, 0.85),
    ("band 0.50-0.70 (default since 26 Nov)", 0.50, 0.70),
    ("band 0.35-0.60", 0.35, 0.60),
    ("band off", None, None),
)


@dataclass(frozen=True)
class Row:
    setting: str
    letters: int
    held: int
    leaked: int
    leaked_and_held: int

    @property
    def held_share(self) -> float:
        return self.held / self.letters if self.letters else 0.0

    @property
    def leak_before(self) -> float:
        return self.leaked / self.letters if self.letters else 0.0

    @property
    def leak_after(self) -> float:
        return (self.leaked - self.leaked_and_held) / self.letters if self.letters else 0.0


def _leaked(rec: DatasetRecord, spans: Sequence[Span]) -> bool:
    covered = [False] * len(rec.text)
    for s in spans:
        for i in range(s.start, min(s.end, len(rec.text))):
            covered[i] = True
    for g in rec.entities:
        if ENTITY_CLASS[g.type] is not EntityClass.MUST:
            continue
        if not all(covered[i] or rec.text[i].isspace() for i in range(g.start, g.end)):
            return True
    return False


def curve(gold: Sequence[DatasetRecord], preds: dict[str, list[Span]]) -> list[Row]:
    prepared = []
    for rec in gold:
        spans = preds.get(rec.doc_id, [])
        prepared.append((rec, spans, redact(rec.text, spans).redacted_text, _leaked(rec, spans)))
    rows = []
    for label, low, high in SETTINGS:
        held = leaked = both = 0
        for rec, spans, redacted, leak in prepared:
            # band off: an empty band (low == high) never matches
            lo, hi = (low, high) if low is not None else (1.0, 1.0)
            h = decide(spans, redacted, rec.lang, low=lo, high=hi).held
            held += h
            leaked += leak
            both += h and leak
        rows.append(Row(label, len(prepared), held, leaked, both))
    return rows


def to_markdown(rows: Sequence[Row], split: str, system: str) -> str:
    out = [
        f"# Review layer: {split} split, system {system}",
        "",
        "Perfect simulated reviewer (gold labels). Synthetic data only. Holding does not change the automatic recall numbers.",
        "",
        "| setting | letters | held | held share | leak rate before review | leak rate after review | held letters per leak caught |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        per = f"{r.held / r.leaked_and_held:.1f}" if r.leaked_and_held else "–"
        out.append(
            f"| {r.setting} | {r.letters} | {r.held} | {100 * r.held_share:.1f}% | {100 * r.leak_before:.1f}% "
            f"| {100 * r.leak_after:.1f}% | {per} |"
        )
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--system", default="C")
    ap.add_argument("--pred-dir", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    try:
        assert_split_allowed(args.split)
        gold = load_split(args.split)
        preds = load_predictions((args.pred_dir or Path("runs") / args.split) / f"{args.system}.jsonl")
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError:
        print(
            f"error: no predictions for system {args.system}; run `make eval SPLIT={args.split}` first", file=sys.stderr
        )
        return 2
    rows = curve(gold, preds)
    out = args.out or Path("docs/results") / args.split
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(rows, args.split, args.system)
    (out / f"review_curve_{args.system}.md").write_text(md, encoding="utf-8")
    payload = [
        asdict(r) | {"held_share": r.held_share, "leak_before": r.leak_before, "leak_after": r.leak_after} for r in rows
    ]
    (out / f"review_curve_{args.system}.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
