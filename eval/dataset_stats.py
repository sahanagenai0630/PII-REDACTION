"""Dataset counts for the dataset card (tracker tasks P1-15 and P3-17).

    python -m eval.dataset_stats --splits train,dev [--manifest data/splits/manifest.json]

Counts only: letters per split and language, gold entities per type and language,
document types, hard-case tags, multi-letter groups, canaries and perturbations.
Never prints letter text or values.

The test split is sealed (hard rule 2), so this script never opens it. Its counts
come from a manifest written at split time, if one exists, and are shown as such.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from privacy_gateway.contracts.dataset import DatasetRecord, Split
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass, EntityType
from privacy_gateway.contracts.span import Lang
from eval.guard import DEFAULT_SPLITS_DIR, assert_split_allowed, load_split

LANG_ORDER = [lang.value for lang in Lang]


@dataclass
class DatasetStats:
    letters: Counter[tuple[str, str]] = field(default_factory=Counter)  # (split, lang)
    entities: Counter[tuple[str, str]] = field(default_factory=Counter)  # (type, lang)
    doc_types: Counter[str] = field(default_factory=Counter)
    hard_tags: Counter[str] = field(default_factory=Counter)
    perturbations: Counter[str] = field(default_factory=Counter)
    hard_letters: int = 0
    canary_letters: int = 0
    groups: set[str] = field(default_factory=set)
    grouped_letters: int = 0
    templates: set[str] = field(default_factory=set)
    n_letters: int = 0

    def add(self, rec: DatasetRecord) -> None:
        self.n_letters += 1
        lang = rec.lang.value
        self.letters[(rec.split.value, lang)] += 1
        for e in rec.entities:
            self.entities[(e.type.value, lang)] += 1
        self.doc_types[rec.doc_type.value] += 1
        self.hard_tags.update(rec.hard_case_tags)
        self.perturbations.update(rec.meta.perturbations)
        self.hard_letters += bool(rec.hard_case_tags)
        self.canary_letters += rec.meta.canary
        if rec.group_id is not None:
            self.groups.add(rec.group_id)
            self.grouped_letters += 1
        self.templates.add(rec.template_id)


def collect(records: Sequence[DatasetRecord]) -> DatasetStats:
    s = DatasetStats()
    for r in records:
        s.add(r)
    return s


def _table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def to_markdown(s: DatasetStats, splits: Sequence[str], manifest: dict[str, Any] | None = None) -> str:
    out: list[str] = [
        f"Splits counted here: {', '.join(splits)}. Letters: {s.n_letters}. Templates: {len(s.templates)}."
    ]

    langs = [lang for lang in LANG_ORDER if any(k[1] == lang for k in s.letters)]
    rows: list[list[Any]] = [
        [sp] + [s.letters[(sp, lang)] for lang in langs] + [sum(s.letters[(sp, lang)] for lang in langs)]
        for sp in splits
    ]
    totals = [sum(s.letters[(sp, lang)] for sp in splits) for lang in langs]
    rows.append(["**all**"] + totals + [sum(totals)])
    rows.append(["share"] + [_pct(t, s.n_letters) for t in totals] + ["100%"])
    out += ["", "### Letters per split and language", "", _table(["split", *langs, "total"], rows)]

    types = [t.value for t in EntityType if any(k[0] == t.value for k in s.entities)]
    erows = []
    for t in types:
        counts = [s.entities[(t, lang)] for lang in langs]
        cls = ENTITY_CLASS[EntityType(t)].value
        flag = " (fewer than 50)" if sum(counts) < 50 and ENTITY_CLASS[EntityType(t)] is EntityClass.MUST else ""
        erows.append([t, cls, *counts, f"{sum(counts)}{flag}"])
    out += ["", "### Gold entities per type and language", "", _table(["type", "class", *langs, "total"], erows)]

    out += ["", "### Document types", "", _table(["doc type", "letters"], sorted(s.doc_types.items()))]
    out += [
        "",
        "### Hard cases, groups and canaries",
        "",
        _table(
            ["measure", "value"],
            [
                ["letters with at least one hard-case tag", f"{s.hard_letters} ({_pct(s.hard_letters, s.n_letters)})"],
                ["multi-letter groups", len(s.groups)],
                ["letters in a group", s.grouped_letters],
                ["canary letters", s.canary_letters],
            ],
        ),
    ]
    if s.hard_tags:
        out += ["", _table(["hard-case tag", "letters"], s.hard_tags.most_common())]
    if s.perturbations:
        out += ["", _table(["perturbation", "letters"], s.perturbations.most_common())]

    if manifest and Split.TEST.value in manifest:
        out += [
            "",
            "### Test split (from the manifest written at split time; the test file was not opened)",
            "",
            "```json",
            json.dumps(manifest[Split.TEST.value], indent=2, sort_keys=True),
            "```",
        ]
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--splits", default="train,dev", help="comma-separated split names (test is refused)")
    ap.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    ap.add_argument("--manifest", type=Path, default=None, help="split-time manifest with the test split's counts")
    args = ap.parse_args(argv)

    splits = [s.strip() for s in args.splits.split(",") if s.strip()]
    try:
        for name in splits:
            assert_split_allowed(name)
        records = [r for name in splits for r in load_split(name, splits_dir=args.splits_dir)]
    except (PermissionError, ValueError, FileNotFoundError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    manifest = (
        json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest and args.manifest.exists() else None
    )
    sys.stdout.write(to_markdown(collect(records), splits, manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
