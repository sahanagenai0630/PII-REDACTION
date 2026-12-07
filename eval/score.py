"""Scorer v1 (docs/project_brief.md section 9). Our own code is the source of truth for every number here.

Definitions, exactly as implemented
-----------------------------------
Breakdown key: (entity type, letter language). The language is the letter's own `lang`
field from the dataset record, so Hindi and Hinglish are always separate rows. Every cell
carries `n` (gold entity count) and `low_confidence` (n < 50).

Which spans are scored:
- MUST types (docs/project_brief.md 6.2) are scored and make up the overall micro numbers.
- NICE (stretch) types are scored the same way but reported in their own section, never in
  the must-mask overall.
- NOT_MASKED types (ORG, LOCATION) are ignored, both gold and predicted.
- Predicted spans are de-duplicated on (start, end, type) within a letter before scoring.

Strict match: same start, end and type. One-to-one by construction after de-duplication.
  recall = gold spans with a strict match / gold spans; precision = predicted spans with a
  strict match / predicted spans.
Lenient match: any overlap (end exclusive) and the same type.
  recall = gold spans overlapped by at least one same-type prediction / gold spans;
  precision = predictions overlapping at least one same-type gold span / predictions.
  This is NOT one-to-one: one prediction covering two gold names counts both as found.
  See eval/nerv_check.py for how this differs from nervaluate.
F1 = 2PR / (P + R), 0 when P + R = 0, None when either is undefined.

Character recall (leak view): for each gold span, the number of its characters covered by
  ANY predicted span of ANY masked type (a wrong type still prevents a leak). Aggregated as
  covered characters / gold characters per cell.
Document leak rate: share of letters with at least one MUST gold span not fully covered by
  predicted characters. Reported per language and overall; n is the letter count.
False-masking rate: predicted characters (union of all predicted masked spans) that fall
  outside every gold span of a masked type (must or nice), divided by the characters outside
  every gold span of a masked type. Gold ORG and LOCATION characters count as non-PII, so
  masking them is false masking. Per language and overall, with the false-masked characters
  also split by predicted type.
Shape-only masks: predicted spans with validated == False, counted per (predicted type,
  language), with their share of that cell's predictions.

Nothing in this module prints or stores letter text or entity values.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from privacy_gateway.contracts.api import System
from privacy_gateway.contracts.dataset import DatasetRecord, Split
from privacy_gateway.contracts.entities import ENTITY_CLASS, MASKED, EntityClass, EntityType
from privacy_gateway.contracts.span import Span
from eval.guard import (
    DatasetLoadError,
    assert_path_allowed,
    assert_split_allowed,
    load_records,
    load_split,
    safe_errors,
)

LOW_CONFIDENCE_N = 50
ALL = "all"
Key = tuple[str, str]  # (entity type or "all", lang or "all")


class PredictionError(ValueError):
    """Predictions don't fit the gold set. The message never contains letter text or values."""


# ---------------------------------------------------------------------------- tallies


@dataclass
class Tally:
    n_gold: int = 0
    n_pred: int = 0
    strict_gold_hit: int = 0
    strict_pred_hit: int = 0
    lenient_gold_hit: int = 0
    lenient_pred_hit: int = 0
    gold_chars: int = 0
    covered_chars: int = 0
    shape_only: int = 0

    def add(self, other: Tally) -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class DocTally:
    n_docs: int = 0
    leaked: int = 0
    false_masked_chars: int = 0
    non_pii_chars: int = 0
    false_masked_by_pred_type: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def add(self, other: DocTally) -> None:
        self.n_docs += other.n_docs
        self.leaked += other.leaked
        self.false_masked_chars += other.false_masked_chars
        self.non_pii_chars += other.non_pii_chars
        for t, c in other.false_masked_by_pred_type.items():
            self.false_masked_by_pred_type[t] += c


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def _f1(p: float | None, r: float | None) -> float | None:
    if p is None or r is None:
        return None
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


# ---------------------------------------------------------------------------- results


@dataclass(frozen=True)
class PRF:
    recall: float | None
    precision: float | None
    f1: float | None
    tp_gold: int
    tp_pred: int


@dataclass(frozen=True)
class CellMetrics:
    type: str
    lang: str
    entity_class: str
    n: int
    n_pred: int
    low_confidence: bool
    strict: PRF
    lenient: PRF
    char_recall: float | None
    gold_chars: int
    covered_chars: int
    shape_only: int
    shape_only_share: float | None

    @classmethod
    def from_tally(cls, key: Key, entity_class: str, t: Tally) -> CellMetrics:
        def prf(gold_hit: int, pred_hit: int) -> PRF:
            r, p = _ratio(gold_hit, t.n_gold), _ratio(pred_hit, t.n_pred)
            return PRF(recall=r, precision=p, f1=_f1(p, r), tp_gold=gold_hit, tp_pred=pred_hit)

        return cls(
            type=key[0],
            lang=key[1],
            entity_class=entity_class,
            n=t.n_gold,
            n_pred=t.n_pred,
            low_confidence=t.n_gold < LOW_CONFIDENCE_N,
            strict=prf(t.strict_gold_hit, t.strict_pred_hit),
            lenient=prf(t.lenient_gold_hit, t.lenient_pred_hit),
            char_recall=_ratio(t.covered_chars, t.gold_chars),
            gold_chars=t.gold_chars,
            covered_chars=t.covered_chars,
            shape_only=t.shape_only,
            shape_only_share=_ratio(t.shape_only, t.n_pred),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "lang": self.lang,
            "class": self.entity_class,
            "n": self.n,
            "n_pred": self.n_pred,
            "low_confidence": self.low_confidence,
            "strict": self.strict.__dict__,
            "lenient": self.lenient.__dict__,
            "char_recall": {"recall": self.char_recall, "covered": self.covered_chars, "total": self.gold_chars},
            "shape_only": {"count": self.shape_only, "share": self.shape_only_share},
        }


@dataclass(frozen=True)
class DocMetrics:
    lang: str
    n_docs: int
    leaked: int
    leak_rate: float | None
    false_masked_chars: int
    non_pii_chars: int
    false_masking_rate: float | None
    false_masked_by_pred_type: dict[str, int]

    @classmethod
    def from_tally(cls, lang: str, t: DocTally) -> DocMetrics:
        return cls(
            lang=lang,
            n_docs=t.n_docs,
            leaked=t.leaked,
            leak_rate=_ratio(t.leaked, t.n_docs),
            false_masked_chars=t.false_masked_chars,
            non_pii_chars=t.non_pii_chars,
            false_masking_rate=_ratio(t.false_masked_chars, t.non_pii_chars),
            false_masked_by_pred_type=dict(sorted(t.false_masked_by_pred_type.items())),
        )


@dataclass(frozen=True)
class ScoreReport:
    """All numbers for one system on one split. Per-cell rows always sit next to any overall number."""

    system: str
    split: str | None
    n_docs: int
    cells: dict[Key, CellMetrics]
    """(type, lang) for MUST types; (type, "all") per type; ("all", lang) and ("all", "all") micro over MUST."""
    nice_cells: dict[Key, CellMetrics]
    """Same layout for NICE (stretch) types, kept out of the must-mask overall."""
    docs: dict[str, DocMetrics]
    """Per language and "all": document leak rate and false-masking rate."""

    @property
    def overall(self) -> CellMetrics:
        return self.cells[(ALL, ALL)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "system": self.system,
            "split": self.split,
            "n_docs": self.n_docs,
            "low_confidence_n": LOW_CONFIDENCE_N,
            "cells": [c.to_dict() for c in self.cells.values()],
            "nice_cells": [c.to_dict() for c in self.nice_cells.values()],
            "docs": [d.__dict__ for d in self.docs.values()],
        }


# ---------------------------------------------------------------------------- scoring


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def _check_preds(rec: DatasetRecord, preds: Sequence[Span]) -> None:
    for i, p in enumerate(preds):
        if p.end > len(rec.text) or not p.matches(rec.text):
            raise PredictionError(f"{rec.doc_id}: predicted span {i} ({p.type}) offsets do not match the letter")


def _score_doc(rec: DatasetRecord, preds: Sequence[Span], tallies: dict[Key, Tally], docs: dict[str, DocTally]) -> None:
    lang = rec.lang.value
    n = len(rec.text)
    golds = [e for e in rec.entities if e.type in MASKED]
    unique: dict[tuple[int, int, EntityType], Span] = {}
    for p in preds:
        if p.type in MASKED:
            unique.setdefault((p.start, p.end, p.type), p)
    pred_list = list(unique.values())
    gold_keys = {(g.start, g.end, g.type) for g in golds}

    covered = bytearray(n)
    for p in pred_list:
        covered[p.start : p.end] = b"\x01" * (p.end - p.start)
    gold_mask = bytearray(n)
    for g in golds:
        gold_mask[g.start : g.end] = b"\x01" * (g.end - g.start)

    leaked = False
    for g in golds:
        t = tallies[(g.type.value, lang)]
        length = g.end - g.start
        hit_chars = sum(covered[g.start : g.end])
        t.n_gold += 1
        t.gold_chars += length
        t.covered_chars += hit_chars
        t.strict_gold_hit += (g.start, g.end, g.type) in unique
        t.lenient_gold_hit += any(p.type == g.type and _overlaps(p.start, p.end, g.start, g.end) for p in pred_list)
        if ENTITY_CLASS[g.type] is EntityClass.MUST and hit_chars < length:
            leaked = True

    for p in pred_list:
        t = tallies[(p.type.value, lang)]
        t.n_pred += 1
        t.strict_pred_hit += (p.start, p.end, p.type) in gold_keys
        t.lenient_pred_hit += any(g.type == p.type and _overlaps(p.start, p.end, g.start, g.end) for g in golds)
        t.shape_only += p.validated is False

    d = DocTally(n_docs=1, leaked=int(leaked))
    d.non_pii_chars = n - sum(gold_mask)
    d.false_masked_chars = sum(1 for i in range(n) if covered[i] and not gold_mask[i])
    for ptype in {p.type for p in pred_list}:
        own = bytearray(n)
        for p in pred_list:
            if p.type == ptype:
                own[p.start : p.end] = b"\x01" * (p.end - p.start)
        fm = sum(1 for i in range(n) if own[i] and not gold_mask[i])
        if fm:
            d.false_masked_by_pred_type[ptype.value] += fm
    docs[lang].add(d)


def _rollup(tallies: Mapping[Key, Tally], cls: EntityClass) -> dict[Key, CellMetrics]:
    """(type, lang) cells plus (type, all), (all, lang) and (all, all) micro rows for one entity class."""
    base = {k: v for k, v in tallies.items() if ENTITY_CLASS[EntityType(k[0])] is cls}
    rolled: dict[Key, Tally] = defaultdict(Tally)
    for (etype, lang), t in base.items():
        for key in ((etype, lang), (etype, ALL), (ALL, lang), (ALL, ALL)):
            rolled[key].add(t)
    rolled.setdefault((ALL, ALL), Tally())

    def order(k: Key) -> tuple[int, int, str, str]:
        return (k[0] == ALL, k[1] == ALL, k[0], k[1])

    return {k: CellMetrics.from_tally(k, cls.value, rolled[k]) for k in sorted(rolled, key=order)}


def score(
    gold: Sequence[DatasetRecord],
    predictions: Mapping[str, Sequence[Span]],
    *,
    system: str,
    split: str | None = None,
) -> ScoreReport:
    """Score one system's predictions against gold letters. A letter with no predictions counts as nothing masked."""
    doc_ids = [r.doc_id for r in gold]
    if len(set(doc_ids)) != len(doc_ids):
        raise PredictionError("gold set has duplicate doc_ids")
    unknown = set(predictions) - set(doc_ids)
    if unknown:
        raise PredictionError(f"{len(unknown)} predicted doc_ids are not in the gold set")

    tallies: dict[Key, Tally] = defaultdict(Tally)
    docs: dict[str, DocTally] = defaultdict(DocTally)
    for rec in gold:
        preds = predictions.get(rec.doc_id, [])
        _check_preds(rec, preds)
        _score_doc(rec, preds, tallies, docs)

    doc_total = DocTally()
    for d in docs.values():
        doc_total.add(d)
    doc_metrics = {lang: DocMetrics.from_tally(lang, docs[lang]) for lang in sorted(docs)}
    doc_metrics[ALL] = DocMetrics.from_tally(ALL, doc_total)

    return ScoreReport(
        system=system,
        split=split,
        n_docs=len(gold),
        cells=_rollup(tallies, EntityClass.MUST),
        nice_cells={k: v for k, v in _rollup(tallies, EntityClass.NICE).items() if v.n or v.n_pred},
        docs=doc_metrics,
    )


# ---------------------------------------------------------------------------- I/O and CLI


def load_predictions(path: Path) -> dict[str, list[Span]]:
    """Prediction JSONL: one line per letter, {"doc_id": ..., "spans": [Span, ...]}."""
    assert_path_allowed(path)
    out: dict[str, list[Span]] = {}
    with Path(path).open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                doc_id = str(raw["doc_id"])
                spans = [Span.model_validate(s) for s in raw["spans"]]
            except json.JSONDecodeError:
                raise PredictionError(f"{Path(path).name} line {lineno}: not valid JSON") from None
            except (KeyError, TypeError):
                raise PredictionError(f"{Path(path).name} line {lineno}: needs doc_id and spans") from None
            except ValidationError as err:
                raise PredictionError(f"{Path(path).name} line {lineno}: {safe_errors(err)}") from None
            if doc_id in out:
                raise PredictionError(f"{Path(path).name} line {lineno}: doc_id {doc_id} appears twice")
            out[doc_id] = spans
    return out


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:5.1f}"


def format_table(report: ScoreReport) -> str:
    """Plain-text tables of counts and rates. Contains no letter text and no values."""
    head = (
        f"{'type':<12} {'lang':<8} {'n':>5} {'pred':>5} {'R strict':>8} {'P strict':>8} "
        f"{'R len':>6} {'P len':>6} {'char R':>6} {'shape':>5}  note"
    )
    out = [f"System {report.system} · split {report.split or '-'} · {report.n_docs} letters", "", head]

    def row(c: CellMetrics) -> str:
        note = "low n" if c.low_confidence else ""
        return (
            f"{c.type:<12} {c.lang:<8} {c.n:>5} {c.n_pred:>5} {_fmt(c.strict.recall):>8} "
            f"{_fmt(c.strict.precision):>8} {_fmt(c.lenient.recall):>6} {_fmt(c.lenient.precision):>6} "
            f"{_fmt(c.char_recall):>6} {c.shape_only:>5}  {note}"
        )

    out += [row(c) for c in report.cells.values()]
    if report.nice_cells:
        out += ["", "Stretch (nice) types, not in the must-mask overall:", head]
        out += [row(c) for c in report.nice_cells.values()]
    out += ["", f"{'lang':<8} {'letters':>7} {'leaked':>6} {'leak %':>6} {'false-mask %':>12}"]
    for d in report.docs.values():
        out.append(f"{d.lang:<8} {d.n_docs:>7} {d.leaked:>6} {_fmt(d.leak_rate):>6} {_fmt(d.false_masking_rate):>12}")
    out += ["", f"Percentages. 'low n' marks cells with fewer than {LOW_CONFIDENCE_N} gold entities."]
    return "\n".join(out)


def _load_gold(gold: str, split: str | None) -> list[DatasetRecord]:
    if gold in {s.value for s in Split}:
        assert_split_allowed(gold)
        records = load_split(gold)
    else:
        records = load_records(Path(gold))
    if split is not None:
        assert_split_allowed(split)
        wrong = sum(1 for r in records if r.split.value != split)
        if wrong:
            raise DatasetLoadError(f"{wrong} gold letters are not in split {split}")
    return records


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.score", description="Score one system's predictions.")
    ap.add_argument("--gold", required=True, help="gold JSONL path, or a split name (train, dev)")
    ap.add_argument("--pred", required=True, type=Path, help="prediction JSONL: {doc_id, spans}")
    ap.add_argument("--system", required=True, choices=[s.value for s in System])
    ap.add_argument("--split", choices=[s.value for s in Split], help="assert every gold letter is in this split")
    ap.add_argument("--out", type=Path, help="write the full report as JSON (no text, no values)")
    args = ap.parse_args(argv)

    try:
        records = _load_gold(args.gold, args.split)
        preds = load_predictions(args.pred)
        report = score(records, preds, system=args.system, split=args.split or _single_split(records))
    except (PermissionError, DatasetLoadError, PredictionError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    print(format_table(report))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


def _single_split(records: Sequence[DatasetRecord]) -> str | None:
    splits = {r.split.value for r in records}
    return splits.pop() if len(splits) == 1 else None


if __name__ == "__main__":
    raise SystemExit(main())
