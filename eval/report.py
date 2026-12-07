"""Report generator, scorer v2 (tracker task P2-16).

    python -m eval.report --split dev [--systems A,B,C,D,BLLM] [--pred-dir runs/dev] [--out docs/results/dev]

Reads one prediction file per system ({pred-dir}/{SYSTEM}.jsonl, the format of eval.score)
and writes report.md and report.json to --out. A system without a prediction file is shown
as "not run". The test split goes through the same guard as everywhere else (hard rule 2).

What the report contains, per docs/project_brief.md section 9:
- recall (strict, lenient, character) and precision (strict, lenient) by entity type x
  language x system, each with its 95% bootstrap interval over letters and n in every row;
  rows with fewer than 50 gold entities are marked as low confidence
- pass-mark groups per system against the PROPOSED marks (eval/pass_marks.py)
- C - A and D - A on NAME and ADDRESS, paired bootstrap, and whether the interval excludes 0
- document leak rate and false-masking rate per language, with intervals
- shape-only masks (validated false) per type and language
Never an average without its per-type and per-language rows next to it, and never letter
text or values.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from privacy_gateway.contracts.api import System
from privacy_gateway.contracts.dataset import DatasetRecord, Split
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass, EntityType
from privacy_gateway.contracts.span import Lang, Span
from eval import pass_marks
from eval.bootstrap import (
    CELL_METRICS,
    DOC_METRICS,
    GROUPS,
    Bootstrap,
    Delta,
    Estimate,
    group_key,
    tabulate,
)
from eval.guard import DatasetLoadError
from eval.score import ALL, LOW_CONFIDENCE_N, Key, PredictionError, _load_gold, load_predictions

SYSTEM_ORDER = [s.value for s in System]
LANG_ORDER = [lang.value for lang in Lang]
MUST_TYPES = [t.value for t in EntityType if ENTITY_CLASS[t] is EntityClass.MUST]
NICE_TYPES = [t.value for t in EntityType if ENTITY_CLASS[t] is EntityClass.NICE]
LOW = "†"

METRIC_TITLES = {
    "recall_strict": "Recall, strict match (same start, end and type)",
    "char_recall": "Character recall, leak view (characters covered by any mask of any type)",
    "recall_lenient": "Recall, lenient match (any overlap, same type)",
    "precision_strict": "Precision, strict match",
    "precision_lenient": "Precision, lenient match",
}


@dataclass
class Report:
    split: str
    n_docs: int
    systems: list[str]
    missing: list[str]
    boot: Bootstrap
    langs: list[str]
    git: str

    @property
    def columns(self) -> list[str]:
        """Systems asked for, run or not, in the standard order."""
        return [s for s in SYSTEM_ORDER if s in self.systems or s in self.missing]


def build(
    gold: Sequence[DatasetRecord], preds: dict[str, dict[str, list[Span]]], split: str, missing: list[str]
) -> Report:
    tables = tabulate(gold, preds)
    langs = [lang for lang in LANG_ORDER if any(r.lang.value == lang for r in gold)]
    return Report(
        split=split,
        n_docs=len(gold),
        systems=list(preds),
        missing=missing,
        boot=Bootstrap(tables),
        langs=langs,
        git=_git_sha(),
    )


def _git_sha() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True)
        # result files written earlier in the same run (docs/results/) are not code changes
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", ".", ":(exclude)docs/results"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return sha.stdout.strip() + ("+uncommitted changes" if dirty.stdout.strip() else "")


# ---------------------------------------------------------------------------- formatting


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}"


def _est(e: Estimate) -> str:
    if e.value is None:
        return "-"
    return f"{_pct(e.value)} ({_pct(e.ci.lo)}–{_pct(e.ci.hi)})"


def _signed(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:+.1f}"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def _n_gold(r: Report, key: Key) -> int:
    # gold counts are the same for every system; take the first
    return r.boot.count(r.systems[0], key, "n_gold") if r.systems else 0


def _n_cell(n: int) -> str:
    return f"{n}{LOW}" if n < LOW_CONFIDENCE_N else str(n)


def _has_any(r: Report, key: Key) -> bool:
    return any(r.boot.count(s, key, "n_gold") or r.boot.count(s, key, "n_pred") for s in r.systems)


def _metric_table(r: Report, metric: str, lang: str, types: Sequence[str], with_all: bool) -> list[str]:
    rows: list[list[str]] = []
    for t in types:
        key = (t, lang)
        if not _has_any(r, key):
            continue
        rows.append([t, _n_cell(_n_gold(r, key))] + [_sys_cell(r, s, key, metric) for s in r.columns])
    if with_all:
        key = (ALL, lang)
        rows.append(["**all must-mask types**", _n_cell(_n_gold(r, key))])
        rows[-1] += [_sys_cell(r, s, key, metric) for s in r.columns]
    if not rows:
        return ["_No entities._"]
    return _table(["type", "n", *r.columns], rows)


def _f1(r: Report, system: str, key: Key, kind: str) -> str:
    """F1 from the point estimates of recall and precision (secondary measure in the dev spec)."""
    if system not in r.systems:
        return "not run" if system in r.missing else "-"
    rec = r.boot.cell(system, key, f"recall_{kind}").value
    prec = r.boot.cell(system, key, f"precision_{kind}").value
    if rec is None or prec is None or rec + prec == 0:
        return "-"
    return f"{100 * 2 * rec * prec / (rec + prec):.1f}"


def _f1_table(r: Report, kind: str) -> list[str]:
    rows: list[list[str]] = []
    for t in MUST_TYPES:
        key = (t, ALL)
        if _has_any(r, key):
            rows.append([t, _n_cell(_n_gold(r, key))] + [_f1(r, s, key, kind) for s in r.columns])
    key = (ALL, ALL)
    rows.append(["**all must-mask types**", _n_cell(_n_gold(r, key))] + [_f1(r, s, key, kind) for s in r.columns])
    return _table(["type", "n", *r.columns], rows)


def _sys_cell(r: Report, system: str, key: Key, metric: str) -> str:
    if system not in r.systems:
        return "not run" if system in r.missing else "-"
    return _est(r.boot.cell(system, key, metric))


def to_markdown(r: Report) -> str:
    sys_list = ", ".join(r.systems) or "none"
    out = [
        f"# Results: {r.split} split",
        "",
        "**All data is synthetic. These results are not evidence of performance on real traffic.**",
        "",
        f"- Letters: {r.n_docs}. Languages: {', '.join(r.langs) or 'none'}.",
        f"- Systems scored: {sys_list}." + (f" Not run: {', '.join(r.missing)}." if r.missing else ""),
        f"- Each cell: value (95% interval), in percent. Intervals from {r.boot.resamples:,} bootstrap resamples "
        f"over letters (seed {r.boot.seed}); every system is resampled on the same letters.",
        f"- n = gold entities in the row. {LOW} = fewer than {LOW_CONFIDENCE_N}: low confidence, read with care.",
        "- Hindi (hi) and Hinglish (hi-Latn) are always separate rows. No single average is reported without "
        "its per-type and per-language rows.",
        f"- Pass marks: **{pass_marks.STATUS}** (frozen at G2).",
        f"- Code version: {r.git}.",
        "",
    ]

    sec = 1
    for metric in ("recall_strict", "char_recall", "recall_lenient", "precision_strict", "precision_lenient"):
        out += [f"## {sec}. {METRIC_TITLES[metric]}", "", "### All languages", ""]
        out += _metric_table(r, metric, ALL, MUST_TYPES, with_all=True)
        for lang in r.langs:
            out += ["", f"### {lang}", ""]
            out += _metric_table(r, metric, lang, MUST_TYPES, with_all=True)
        out.append("")
        sec += 1

    out += [f"## {sec}. F1 (secondary measure), all languages", ""]
    out += ["F1 combines recall and precision (their harmonic mean), from the point estimates above.", ""]
    for kind in ("strict", "lenient"):
        out += [f"### {kind.capitalize()} match", ""]
        out += _f1_table(r, kind)
        out.append("")
    sec += 1

    out += [f"## {sec}. Pass-mark groups ({pass_marks.STATUS} marks)", ""]
    out += [
        "Checked against strict recall and against character recall, because which one the marks apply to is "
        "still open with the leads (D3). 'yes' means the point estimate meets the mark; the interval shows how "
        "sure that is.",
        "",
    ]
    for s in r.systems:
        out += [f"### System {s}", ""]
        out += _pass_mark_table(r, s)
        out.append("")
    sec += 1

    out += [f"## {sec}. Hybrid versus rules on NAME and ADDRESS", ""]
    out += [
        "Difference in percentage points, paired bootstrap over the same letters. The proposed mark: C or D beats "
        "A on NAME and ADDRESS with the interval excluding 0.",
        "",
    ]
    out += _delta_table(r)
    out.append("")
    sec += 1

    out += [f"## {sec}. Document leak rate and false masking", ""]
    out += [
        "Leak rate: share of letters with at least one must-mask detail not fully covered. False masking: masked "
        "characters outside every gold span, over all non-personal characters. n = letters.",
        "",
    ]
    for metric, title in (("leak_rate", "Document leak rate"), ("false_masking_rate", "False-masking rate")):
        out += [f"### {title}", ""]
        rows = []
        for lang in [ALL, *r.langs]:
            n = r.boot.doc_count(r.systems[0], lang, "n_docs") if r.systems else 0
            cells = [
                _est(r.boot.doc(s, lang, metric)) if s in r.systems else ("not run" if s in r.missing else "-")
                for s in r.columns
            ]
            rows.append([lang, str(n), *cells])
        out += _table(["language", "n", *r.columns], rows)
        out.append("")
    sec += 1

    out += [f"## {sec}. Shape-only masks (rule masked the shape, checksum failed)", ""]
    out += ["Count and share of that row's predicted spans. These count in precision like any other prediction.", ""]
    shape_rows = []
    for lang in [ALL, *r.langs]:
        for t in MUST_TYPES + NICE_TYPES:
            key = (t, lang)
            if not any(r.boot.count(s, key, "shape_only") for s in r.systems):
                continue
            cells = []
            for s in r.columns:
                if s not in r.systems:
                    cells.append("not run" if s in r.missing else "-")
                    continue
                c, p = r.boot.count(s, key, "shape_only"), r.boot.count(s, key, "n_pred")
                cells.append(f"{c} ({_pct(c / p if p else None)}%)")
            shape_rows.append([t, lang, *cells])
    out += _table(["type", "language", *r.columns], shape_rows) if shape_rows else ["_None._"]
    out.append("")
    sec += 1

    nice = [t for t in NICE_TYPES if _has_any(r, (t, ALL))]
    if nice:
        out += [f"## {sec}. Stretch (nice-to-have) types, not in any must-mask number", ""]
        for metric in ("recall_strict", "precision_strict"):
            out += [f"### {METRIC_TITLES[metric]}", ""]
            out += _metric_table(r, metric, ALL, nice, with_all=False)
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def _meets(e: Estimate, mark: float) -> str:
    return "-" if e.value is None else ("yes" if e.value >= mark else "**no**")


def _pass_mark_table(r: Report, s: str) -> list[str]:
    rows = []
    for g, mark in pass_marks.PASS_MARKS.items():
        key = (group_key(g), ALL)
        rs, rc = r.boot.cell(s, key, "recall_strict"), r.boot.cell(s, key, "char_recall")
        ps = r.boot.cell(s, key, "precision_strict")
        recall_mark = f"{_pct(mark.recall)}" + (
            f" (also {_pct(mark.also_report_recall)})" if mark.also_report_recall else ""
        )
        also = ""
        if mark.also_report_recall:
            also = f"; vs {_pct(mark.also_report_recall)}: {_meets(rs, mark.also_report_recall)}"
        rows.append(
            [
                g,
                _n_cell(_n_gold(r, key)),
                recall_mark,
                _est(rs),
                _meets(rs, mark.recall) + also,
                _est(rc),
                _meets(rc, mark.recall),
                _pct(mark.precision_floor),
                _est(ps),
                _meets(ps, mark.precision_floor),
            ]
        )
    overall = (ALL, ALL)
    po = r.boot.cell(s, overall, "precision_strict")
    rows.append(
        [
            "**overall (micro)**",
            _n_cell(_n_gold(r, overall)),
            "reported",
            _est(r.boot.cell(s, overall, "recall_strict")),
            "",
            _est(r.boot.cell(s, overall, "char_recall")),
            "",
            _pct(pass_marks.OVERALL_PRECISION_FLOOR),
            _est(po),
            _meets(po, pass_marks.OVERALL_PRECISION_FLOOR),
        ]
    )
    header = [
        "group",
        "n",
        "recall mark",
        "strict recall",
        "meets",
        "char recall",
        "meets",
        "precision floor",
        "strict precision",
        "meets",
    ]
    return _table(header, rows)


def deltas(r: Report) -> list[tuple[str, str, str, str, Delta | None]]:
    """(comparison, type, metric, other system, delta or None when a system was not run)."""
    out: list[tuple[str, str, str, str, Delta | None]] = []
    for other in ("C", "D"):
        for t in pass_marks.HYBRID_TYPES:
            for metric in ("recall_strict", "char_recall"):
                ok = "A" in r.systems and other in r.systems
                d = r.boot.delta("A", other, (t, ALL), metric) if ok else None
                out.append((f"{other} − A", t, metric, other, d))
    return out


def _delta_table(r: Report) -> list[str]:
    rows = []
    for label, t, metric, _, d in deltas(r):
        name = "strict recall" if metric == "recall_strict" else "char recall"
        if d is None:
            rows.append([label, t, name, "not run", "", ""])
        elif d.value is None:
            rows.append([label, t, name, "no data", "", ""])
        else:
            ci = f"{_signed(d.ci.lo)} to {_signed(d.ci.hi)}"
            rows.append([label, t, name, _signed(d.value), ci, "yes" if d.excludes_zero else "**no**"])
    return _table(["comparison", "type", "metric", "difference", "95% interval", "interval excludes 0"], rows)


def to_json(r: Report) -> dict[str, Any]:
    cells = []
    for s in r.systems:
        for key in r.boot.tables.cell_keys:
            cells.append(
                {
                    "system": s,
                    "type": key[0],
                    "lang": key[1],
                    "n": r.boot.count(s, key, "n_gold"),
                    "n_pred": r.boot.count(s, key, "n_pred"),
                    "low_confidence": r.boot.count(s, key, "n_gold") < LOW_CONFIDENCE_N,
                    "shape_only": r.boot.count(s, key, "shape_only"),
                    **{m: r.boot.cell(s, key, m).to_dict() for m in CELL_METRICS},
                }
            )
    docs = [
        {"system": s, "lang": lang, **{m: r.boot.doc(s, lang, m).to_dict() for m in DOC_METRICS}}
        for s in r.systems
        for lang in r.boot.tables.doc_keys
    ]
    return {
        "split": r.split,
        "n_docs": r.n_docs,
        "systems": r.systems,
        "not_run": r.missing,
        "bootstrap": {
            "resamples": r.boot.resamples,
            "seed": r.boot.seed,
            "unit": "letter",
            "interval": "95% percentile",
        },
        "low_confidence_n": LOW_CONFIDENCE_N,
        "pass_marks_status": pass_marks.STATUS,
        "groups": {g: sorted(t.value for t in ts) for g, ts in GROUPS.items()},
        "git": r.git,
        "synthetic_only": True,
        "cells": cells,
        "docs": docs,
        "deltas": [
            {"comparison": label, "type": t, "metric": m, **(d.to_dict() if d else {"not_run": True})}
            for label, t, m, _, d in deltas(r)
        ],
    }


# ---------------------------------------------------------------------------- CLI


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.report", description="Write the full results table.")
    ap.add_argument("--split", required=True, choices=[s.value for s in Split])
    ap.add_argument("--gold", help="gold JSONL path (default: the split file in data/splits/)")
    ap.add_argument("--systems", default=",".join(SYSTEM_ORDER))
    ap.add_argument("--pred-dir", type=Path, help="folder with {SYSTEM}.jsonl (default runs/<split>)")
    ap.add_argument("--out", type=Path, help="output folder (default docs/results/<split>)")
    args = ap.parse_args(argv)

    wanted = [s.strip() for s in args.systems.split(",") if s.strip()]
    bad = [s for s in wanted if s not in SYSTEM_ORDER]
    if bad:
        print(f"error: unknown system(s) {', '.join(bad)}; use {', '.join(SYSTEM_ORDER)}", file=sys.stderr)
        return 2
    pred_dir = args.pred_dir or Path("runs") / args.split
    out_dir = args.out or Path("docs/results") / args.split
    try:
        gold = _load_gold(args.gold or args.split, args.split)
        preds: dict[str, dict[str, list[Span]]] = {}
        missing: list[str] = []
        for s in wanted:
            path = pred_dir / f"{s}.jsonl"
            if path.exists():
                preds[s] = load_predictions(path)
            else:
                missing.append(s)
        if not preds:
            raise PredictionError(f"no prediction files found in {pred_dir} for {', '.join(wanted)}")
        report = build(gold, preds, args.split, missing)
    except (PermissionError, DatasetLoadError, PredictionError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(to_markdown(report), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(to_json(report), indent=2), encoding="utf-8")
    print(
        f"wrote {out_dir / 'report.md'} and {out_dir / 'report.json'} ({report.n_docs} letters, {len(preds)} systems)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
