"""Cross-check against nervaluate (pinned: nervaluate==1.2.1, MIT).

Our spans have EXCLUSIVE ends. nervaluate 1.2.1 treats `end` as INCLUSIVE (its overlap test is
`pred.start > true.end or pred.end < true.start`, and lengths are `end - start + 1`), so we pass
`end - 1`.

Where nervaluate and eval/score.py agree, and where they don't (our code is the source of truth):

- Strict ("strict"): same counts when every prediction either matches a gold span exactly or
  overlaps none. nervaluate matches greedily in list order: a prediction that only overlaps a
  gold span is marked "incorrect" and consumes that gold span, so a later exact prediction of
  the same span is counted spurious. We count the exact match.
- Lenient ("ent_type"): same counts when matches are one-to-one. nervaluate pairs each
  prediction with at most one gold span, so one prediction covering two gold spans finds only
  one; our lenient recall counts both as found (the leak view). nervaluate also requires the
  overlap to be at least 1% of the gold span, so a one-character overlap on a gold span longer
  than 100 characters (a long address) is not a match there; any overlap is a match for us.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from nervaluate import Evaluator  # type: ignore[import-untyped]

SpanTuple = tuple[int, int, str]  # (start, end exclusive, type)


def nervaluate_counts(
    gold_by_doc: Sequence[Sequence[SpanTuple]], pred_by_doc: Sequence[Sequence[SpanTuple]], tags: Sequence[str]
) -> dict[str, dict[str, dict[str, int]]]:
    """Per-tag {"strict"|"ent_type": {"correct", "possible", "actual"}} from nervaluate."""

    def conv(docs: Sequence[Sequence[SpanTuple]]) -> list[list[dict[str, Any]]]:
        return [[{"label": t, "start": s, "end": e - 1} for s, e, t in doc] for doc in docs]

    res = Evaluator(conv(gold_by_doc), conv(pred_by_doc), tags=list(tags), loader="dict").evaluate()
    out: dict[str, dict[str, dict[str, int]]] = {}
    for tag, by_strategy in res["entities"].items():
        out[tag] = {
            name: {"correct": r.correct, "possible": r.possible, "actual": r.actual}
            for name, r in by_strategy.items()
            if name in ("strict", "ent_type")
        }
    return out
