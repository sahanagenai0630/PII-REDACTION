"""Label review of 200 generated letters (tracker task P1-14).

Step 1, sample and write a review sheet (never from the sealed test split):

    python -m eval.label_review sample --splits train,dev --n 200 --out data/scratch/label_review

This writes two files to the (git-ignored) output folder:
- sheet.md: each letter with its gold labels numbered, to read while reviewing
- review.csv: one row per gold label, with an empty `verdict` column to fill in

Verdicts: ok, wrong_type, wrong_span, not_pii. For a personal detail the labels
missed, add a row with entity_idx `missing`, its type, and verdict `missing`.

Step 2, score the filled-in sheet:

    python -m eval.label_review score --csv data/scratch/label_review/review.csv

Label error rate = (wrong_type + wrong_span + not_pii + missing) / (labels reviewed + missing),
with a 95% bootstrap interval that resamples letters (1,000 resamples, fixed seed). The
fixes list for Suraj names doc ids, label numbers and verdicts, never values.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import EntityType
from eval.guard import DEFAULT_SPLITS_DIR, assert_split_allowed, load_split

VERDICTS = ("ok", "wrong_type", "wrong_span", "not_pii", "missing")
ERRORS = frozenset(VERDICTS) - {"ok"}
COLUMNS = ["doc_id", "lang", "entity_idx", "type", "start", "end", "verdict", "correct_type", "note"]
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 20261125


class ReviewError(ValueError):
    pass


def sample(records: Sequence[DatasetRecord], n: int, seed: int = 7) -> list[DatasetRecord]:
    """Stratified by language, in proportion to the pool, at least one letter per language. Deterministic."""
    if n >= len(records):
        return sorted(records, key=lambda r: r.doc_id)
    by_lang: dict[str, list[DatasetRecord]] = defaultdict(list)
    for r in sorted(records, key=lambda r: r.doc_id):
        by_lang[r.lang.value].append(r)
    rng = random.Random(seed)
    quota = {lang: max(1, round(n * len(rs) / len(records))) for lang, rs in by_lang.items()}
    while sum(quota.values()) > n:  # rounding can overshoot; trim the largest
        quota[max(quota, key=lambda k: quota[k])] -= 1
    while sum(quota.values()) < n:
        spare = [k for k in quota if quota[k] < len(by_lang[k])]
        quota[max(spare, key=lambda k: len(by_lang[k]) - quota[k])] += 1
    picked = [r for lang, rs in sorted(by_lang.items()) for r in rng.sample(rs, min(quota[lang], len(rs)))]
    return sorted(picked, key=lambda r: r.doc_id)


def write_sheet(records: Sequence[DatasetRecord], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet, table = out_dir / "sheet.md", out_dir / "review.csv"
    parts = ["# Label review sheet (synthetic letters; local file, never committed)\n"]
    for r in records:
        parts.append(f"\n## {r.doc_id} · {r.lang.value} · {r.doc_type.value} · {r.template_id}\n\n```\n{r.text}\n```\n")
        parts += [f"{i}. {e.type.value} [{e.start}:{e.end}] `{e.value}`\n" for i, e in enumerate(r.entities)]
        if not r.entities:
            parts.append("(no gold labels)\n")
    sheet.write_text("".join(parts), encoding="utf-8")
    with table.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in records:
            for i, e in enumerate(r.entities):
                w.writerow({"doc_id": r.doc_id, "lang": r.lang.value, "entity_idx": i, "type": e.type.value,
                            "start": e.start, "end": e.end, "verdict": "", "correct_type": "", "note": ""})  # fmt: skip
    return sheet, table


@dataclass(frozen=True)
class ReviewRow:
    doc_id: str
    lang: str
    entity_idx: str
    type: str
    verdict: str
    correct_type: str
    note: str


def read_review(path: Path) -> list[ReviewRow]:
    rows: list[ReviewRow] = []
    with path.open(newline="", encoding="utf-8") as fh:
        for lineno, raw in enumerate(csv.DictReader(fh), start=2):
            verdict = (raw.get("verdict") or "").strip().lower()
            if verdict not in VERDICTS:
                raise ReviewError(
                    f"line {lineno}: verdict must be one of {', '.join(VERDICTS)} (blank means not reviewed)"
                )
            etype = (raw.get("type") or "").strip().upper()
            if etype not in EntityType.__members__:
                raise ReviewError(f"line {lineno}: unknown entity type")
            idx = (raw.get("entity_idx") or "").strip()
            if (verdict == "missing") != (idx == "missing"):
                raise ReviewError(f"line {lineno}: use entity_idx 'missing' exactly when the verdict is 'missing'")
            rows.append(ReviewRow(raw["doc_id"].strip(), (raw.get("lang") or "").strip(), idx, etype, verdict,
                                  (raw.get("correct_type") or "").strip().upper(), (raw.get("note") or "").strip()))  # fmt: skip
    if not rows:
        raise ReviewError("the review sheet is empty")
    return rows


def _rate(rows: Sequence[ReviewRow]) -> float | None:
    return sum(r.verdict in ERRORS for r in rows) / len(rows) if rows else None


def summarise(rows: Sequence[ReviewRow]) -> str:
    by_doc: dict[str, list[ReviewRow]] = defaultdict(list)
    for r in rows:
        by_doc[r.doc_id].append(r)
    docs = sorted(by_doc)
    rate = _rate(rows)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    boots = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        pick = rng.integers(0, len(docs), len(docs))
        resampled = [r for i in pick for r in by_doc[docs[i]]]
        boots.append(_rate(resampled) or 0.0)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    verdicts = Counter(r.verdict for r in rows)
    bad_docs = sum(any(r.verdict in ERRORS for r in rs) for rs in by_doc.values())

    out = [
        f"Letters reviewed: {len(docs)}. Labels reviewed: {len(rows) - verdicts['missing']}. Missing labels found: {verdicts['missing']}.",
        "",
        (
            f"**Label error rate: {100 * (rate or 0):.1f}%** (95% bootstrap interval {100 * lo:.1f}% to "
            f"{100 * hi:.1f}%, resampling letters, {BOOTSTRAP_RESAMPLES} resamples)."
        ),
        f"Letters with at least one label error: {bad_docs} of {len(docs)}.",
        "",
        "| verdict | count |",
        "|---|---|",
        *[f"| {v} | {verdicts[v]} |" for v in VERDICTS],
        "",
        "| type | reviewed | errors | error rate |",
        "|---|---|---|---|",
    ]
    by_type: dict[str, list[ReviewRow]] = defaultdict(list)
    for r in rows:
        by_type[r.type].append(r)
    for t in sorted(by_type):
        rs = by_type[t]
        flag = " (fewer than 50)" if len(rs) < 50 else ""
        out.append(
            f"| {t} | {len(rs)}{flag} | {sum(r.verdict in ERRORS for r in rs)} | {100 * (_rate(rs) or 0):.1f}% |"
        )
    by_lang: dict[str, list[ReviewRow]] = defaultdict(list)
    for r in rows:
        by_lang[r.lang].append(r)
    out += ["", "| language | reviewed | error rate |", "|---|---|---|"]
    out += [f"| {lang} | {len(rs)} | {100 * (_rate(rs) or 0):.1f}% |" for lang, rs in sorted(by_lang.items())]
    fixes = [r for r in rows if r.verdict in ERRORS]
    out += ["", "### Fixes for the generator (doc id, label number, verdict; no values)", ""]
    out += [f"- {r.doc_id} · label {r.entity_idx} · {r.type} · {r.verdict}"
            + (f" → {r.correct_type}" if r.correct_type else "") + (f" · {r.note}" if r.note else "") for r in fixes]  # fmt: skip
    if not fixes:
        out.append("- none")
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Label review: sample letters, then score the filled-in sheet")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--splits", default="train,dev")
    s.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    s.add_argument("--n", type=int, default=200)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--out", type=Path, default=Path("data/scratch/label_review"))
    c = sub.add_parser("score")
    c.add_argument("--csv", type=Path, required=True)
    args = ap.parse_args(argv)

    try:
        if args.cmd == "sample":
            splits = [x.strip() for x in args.splits.split(",") if x.strip()]
            for name in splits:
                assert_split_allowed(name)
            pool = [r for name in splits for r in load_split(name, splits_dir=args.splits_dir)]
            picked = sample(pool, args.n, args.seed)
            sheet, table = write_sheet(picked, args.out)
            langs = Counter(r.lang.value for r in picked)
            print(f"sampled {len(picked)} letters ({', '.join(f'{k} {v}' for k, v in sorted(langs.items()))})")
            print(f"read {sheet}, fill in {table}")
        else:
            sys.stdout.write(summarise(read_review(args.csv)))
    except (PermissionError, ValueError, FileNotFoundError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
