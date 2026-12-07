"""Round-trip utility study (docs/project_brief.md 9, dev spec 6): does masking hurt what the AI produces?

    python -m eval.roundtrip --split dev --system C [--n-intent 60] [--n-reply 30] [--seed 7]

Each sampled letter goes to the SAME LLM twice:
- the original letter, through the labelled `baseline_unredacted` mode (synthetic only, eval runs only,
  canary letters excluded, counted on its own line, never a leak);
- the redacted letter, through the normal path (outbound check, then restore).

Measured on the redacted path, compared with the baseline:
- intent agreement: same request type from both versions; and accuracy against the letter's known type;
- detail retention: of the personal details the baseline reply mentions, how many the restored reply
  also mentions (with the exact value);
- restoration: placeholders used and restored, invented (not in the map), ambiguous (no number),
  and any real value appearing in the raw LLM reply (must be 0: the LLM never saw one).

Held letters are not sent on the redacted path, so they are counted and left out. Output holds totals
only, never letter text. A human rating sheet (git-ignored) is written for a sample of reply pairs.
The test split is refused before G3.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import ParamSpec, TypeVar

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass
from privacy_gateway.contracts.span import Span
from eval.guard import SealedSplitError, load_split
from eval.score import load_predictions
from privacy_gateway.engine import llm
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.tokenise import TOLERANT_RE, redact, restore

P = ParamSpec("P")
R = TypeVar("R")

INTENTS = ("charge_dispute", "detail_update", "complaint", "claim", "other")
EXPECTED = {
    "complaint": "complaint",
    "claim_email": "claim",
    "detail_update": "detail_update",
    "charge_dispute": "charge_dispute",
}
SHEET_DIR = Path("data/scratch/roundtrip")


@dataclass
class Study:
    system: str
    provider: str = ""
    candidates: int = 0
    held_skipped: int = 0
    canary_letters_excluded: int = 0
    baseline_calls: int = 0
    # intent
    intent_letters: int = 0
    intent_agree: int = 0
    intent_known: int = 0
    intent_right_baseline: int = 0
    intent_right_redacted: int = 0
    # replies
    reply_letters: int = 0
    details_in_baseline: int = 0
    details_kept: int = 0
    placeholders_used: int = 0
    restored: int = 0
    invented: int = 0
    ambiguous: int = 0
    letters_with_invented: int = 0
    real_values_in_raw_reply: int = 0
    seconds_baseline: list[float] = field(default_factory=list)
    seconds_redacted: list[float] = field(default_factory=list)


def _intent(reply: str) -> str | None:
    low = reply.lower().replace("-", "_").replace(" ", "_")
    for label in INTENTS:
        if label in low:
            return label
    return None


def _must_values(rec: DatasetRecord) -> list[str]:
    return [rec.text[g.start : g.end] for g in rec.entities if ENTITY_CLASS[g.type] is EntityClass.MUST]


def _timed(fn: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> tuple[R, float]:
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, time.perf_counter() - t0


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def run(
    gold: Sequence[DatasetRecord],
    preds: dict[str, list[Span]],
    system: str,
    n_intent: int,
    n_reply: int,
    seed: int,
    sheet: Path | None = None,
) -> Study:
    st = Study(system=system)
    canary_values = frozenset(v for r in gold if r.meta.canary for v in _must_values(r))
    pool = []
    for rec in gold:
        if rec.meta.canary:
            st.canary_letters_excluded += 1
            continue
        if not _must_values(rec):
            continue
        spans = preds.get(rec.doc_id, [])
        red = redact(rec.text, spans)
        st.candidates += 1
        if decide(spans, red.redacted_text, rec.lang).held:
            st.held_skipped += 1
            continue
        pool.append((rec, red))
    rng = random.Random(seed)
    rng.shuffle(pool)
    pairs: list[tuple[str, str, str]] = []

    for i, (rec, red) in enumerate(pool[:n_intent]):
        (base, _), tb = _timed(llm.complete_baseline, "classify_intent", rec.text, canary_values, eval_run=True)
        (mine, st.provider), tr = _timed(llm.complete, "classify_intent", red.redacted_text)
        st.seconds_baseline.append(tb)
        st.seconds_redacted.append(tr)
        st.intent_letters += 1
        a, b = _intent(base), _intent(mine)
        st.intent_agree += a is not None and a == b
        want = EXPECTED.get(rec.doc_type)
        if want:
            st.intent_known += 1
            st.intent_right_baseline += a == want
            st.intent_right_redacted += b == want
        print(f"  intent {i + 1}/{min(n_intent, len(pool))}", file=sys.stderr)

    for i, (rec, red) in enumerate(pool[:n_reply]):
        (base, _), tb = _timed(llm.complete_baseline, "draft_reply", rec.text, canary_values, eval_run=True)
        (mine, _), tr = _timed(llm.complete, "draft_reply", red.redacted_text)
        st.seconds_baseline.append(tb)
        st.seconds_redacted.append(tr)
        st.reply_letters += 1
        r = restore(mine, red.mapping)
        st.placeholders_used += len(TOLERANT_RE.findall(mine))
        st.restored += len(r.restored)
        st.invented += len(r.invented)
        st.ambiguous += len(r.ambiguous)
        st.letters_with_invented += bool(r.invented)
        values = _must_values(rec)
        st.real_values_in_raw_reply += sum(1 for v in values if len(v) >= 4 and v in mine)
        in_base = [v for v in set(values) if _squash(v) in _squash(base)]
        st.details_in_baseline += len(in_base)
        st.details_kept += sum(1 for v in in_base if _squash(v) in _squash(r.restored_text))
        if len(pairs) < 20:
            pairs.append((rec.doc_id, base, r.restored_text))
        print(f"  reply {i + 1}/{min(n_reply, len(pool))}", file=sys.stderr)

    st.baseline_calls = llm.BASELINE_CALLS
    if sheet is not None and pairs:
        _write_sheet(sheet, pairs)
    return st


def _write_sheet(path: Path, pairs: list[tuple[str, str, str]]) -> None:
    """Human rating sheet (synthetic letters, git-ignored scratch): A and B in random order per letter."""
    path.mkdir(parents=True, exist_ok=True)
    rng = random.Random(11)
    lines = [
        "# Round-trip rating sheet",
        "",
        "For each letter, rate both replies 1-5: correct, helpful, polite, right personal details.",
        "A and B are shuffled; the key is in key.csv. Synthetic letters only.",
        "",
    ]
    key = ["doc_id,A,B"]
    for doc_id, base, restored in pairs:
        first_is_base = rng.random() < 0.5
        a, b = (base, restored) if first_is_base else (restored, base)
        key.append(
            f"{doc_id},{'baseline' if first_is_base else 'redacted'},{'redacted' if first_is_base else 'baseline'}"
        )
        lines += [f"## {doc_id}", "", "**A**", "", a, "", "**B**", "", b, "", "Score A: __  Score B: __", ""]
    (path / "sheet.md").write_text("\n".join(lines), encoding="utf-8")
    (path / "key.csv").write_text("\n".join(key) + "\n", encoding="utf-8")


def _ratio(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}% ({a}/{b})" if b else "–"


def _median(xs: list[float]) -> str:
    if not xs:
        return "–"
    s = sorted(xs)
    return f"{s[len(s) // 2]:.1f} s"


def to_markdown(st: Study, split: str) -> str:
    return "\n".join(
        [
            f"# Round-trip utility: {split} split, system {st.system}",
            "",
            f"Same LLM for both versions: `{st.provider}`. Synthetic letters only. The original letters went out only through the "
            "labelled baseline mode, which is reported here on its own line and is never a leak.",
            "",
            "| | |",
            "|---|---|",
            f"| Letters eligible | {st.candidates} (held for review, so not sent: {st.held_skipped}; canary letters excluded: {st.canary_letters_excluded}) |",
            f"| **Same request type from original and masked letter** | **{_ratio(st.intent_agree, st.intent_letters)}** |",
            f"| Request type right, original letter | {_ratio(st.intent_right_baseline, st.intent_known)} |",
            f"| Request type right, masked letter | {_ratio(st.intent_right_redacted, st.intent_known)} |",
            f"| **Personal details kept in the reply** (mentioned in the original-letter reply and also, exactly, in the restored reply) | **{_ratio(st.details_kept, st.details_in_baseline)}** |",
            f"| Placeholders the AI used / restored | {st.placeholders_used} / {st.restored} |",
            f"| Placeholders the AI made up (flagged, never filled) | {st.invented} in {st.letters_with_invented} of {st.reply_letters} replies |",
            f"| Placeholders without a number (flagged) | {st.ambiguous} |",
            f"| Real values in the raw reply on the masked path | {st.real_values_in_raw_reply} (must be 0) |",
            f"| Median time per call, original / masked | {_median(st.seconds_baseline)} / {_median(st.seconds_redacted)} |",
            f"| Baseline-mode calls (reported separately) | {st.baseline_calls} |",
            "",
            "Wrong-person restores across multi-letter groups: not measured (the dataset has no groups). "
            "Human and LLM-judge quality scores: not yet done; a rating sheet is written to data/scratch/roundtrip/.",
            "",
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="round-trip utility: original vs masked letter through the same LLM")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--system", default="C")
    ap.add_argument("--n-intent", type=int, default=60)
    ap.add_argument("--n-reply", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--max-tokens", type=int, default=220)
    ap.add_argument("--pred-dir", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if not llm.synthetic_only():
        print("error: set SYNTHETIC_ONLY=true (the baseline sends original synthetic letters)", file=sys.stderr)
        return 2
    try:
        gold = load_split(args.split)
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    llm.MAX_TOKENS = args.max_tokens
    preds = load_predictions((args.pred_dir or Path("runs") / args.split) / f"{args.system}.jsonl")
    st = run(gold, preds, args.system, args.n_intent, args.n_reply, args.seed, sheet=SHEET_DIR)
    out = args.out or Path("docs/results") / args.split
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(st, args.split)
    (out / f"roundtrip_{args.system}.md").write_text(md, encoding="utf-8")
    payload = asdict(st)
    (out / f"roundtrip_{args.system}.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
