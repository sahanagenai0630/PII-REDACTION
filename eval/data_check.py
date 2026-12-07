"""Generated-data leak check (docs/project_brief.md 8): validated IDs in a letter that are not in its gold labels.

    python -m eval.data_check --splits train,dev

An unlabelled but checksum-valid ID means the generator put personal data in a letter without a
label, which would make correct masks count as false positives (and hide a real leak). Counts and
document ids only, never letter text or values. The test split is refused before G3.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Sequence

from eval.guard import SealedSplitError, load_split
from privacy_gateway.engine import rules


def check(splits: Sequence[str]) -> tuple[Counter[str], list[str], int]:
    by_type: Counter[str] = Counter()
    docs: list[str] = []
    letters = 0
    for split in splits:
        for rec in load_split(split):
            letters += 1
            gold = [(g.start, g.end) for g in rec.entities]
            found = False
            for s in rules.detect_ids(rec.text, rec.lang.value):
                if not s.validated:
                    continue
                if not any(s.start < e and b < s.end for b, e in gold):
                    by_type[s.type] += 1
                    found = True
            if found:
                docs.append(rec.doc_id)
    return by_type, docs, letters


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="validated IDs that are not labelled")
    ap.add_argument("--splits", default="train,dev")
    args = ap.parse_args(argv)
    try:
        by_type, docs, letters = check([s.strip() for s in args.splits.split(",") if s.strip()])
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{letters} letters checked; {len(docs)} with an unlabelled validated ID")
    for t, n in by_type.most_common():
        print(f"  {t}: {n}")
    if docs:
        print("first documents:", ", ".join(docs[:15]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
