"""Adversarial robustness: do the detectors still mask IDs written in tricky or hostile ways?

    python -m eval.robustness_adversarial --split dev [--letters 120] [--systems A,B,C]

Takes dev letters and rewrites every structured identifier (PAN, Aadhaar, card, IBAN, phone, account,
policy, claim, national IDs ...) with one perturbation at a time, keeping the rest of the letter as it
is. Gold offsets are recomputed for the rewritten values, so scoring stays exact.

Perturbations (each a way real or adversarial text can hide an ID):
  clean               unchanged, the baseline
  zero_width          zero-width spaces inside the ID           (copy-paste artefacts, evasion)
  fullwidth_digits    full-width digits ０-９                     (East-Asian keyboards, evasion)
  devanagari_digits   Devanagari digits ०-९                      (Hindi letters)
  extra_separators    a hyphen every three characters           (manual formatting)
  line_break          the ID split by a line break              (wrapped mail text)
  lowercase           letters in lowercase                      (careless typing)
  homoglyphs          O/0, I/1, S/5 swapped for Cyrillic/look-alikes (deliberate evasion)

Metric: share of perturbed identifiers fully masked (every visible character covered), per system.
Names, addresses and dates are left untouched. Counts and types only: no letter text in the output.
The test split is refused before G3 (eval/guard.py).
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from privacy_gateway.contracts.dataset import DatasetRecord
from eval.guard import load_split
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import raw_detect
from privacy_gateway.engine.normalise import normalise

ROOT = Path(__file__).resolve().parent.parent
CONTEXT = {"NAME", "ADDRESS", "DOB"}
INVISIBLE = {"​", "‌", "‍", "⁠", "﻿"}

FULLWIDTH = str.maketrans("0123456789", "０１２３４５６７８９")
DEVANAGARI = str.maketrans("0123456789", "०१२३४५६७८९")
# Cyrillic and other look-alikes that NFKC does NOT fold back to ASCII
HOMOGLYPH = str.maketrans({"O": "О", "A": "А", "E": "Е", "K": "К", "P": "Р", "C": "С", "X": "Х", "0": "О", "1": "l"})


def _zero_width(v: str) -> str:
    mid = max(1, len(v) // 2)
    return v[:mid] + "​" + v[mid:]


def _separators(v: str) -> str:
    compact = v.replace(" ", "")
    return "-".join(compact[i : i + 3] for i in range(0, len(compact), 3))


def _line_break(v: str) -> str:
    compact = v.replace(" ", "")
    mid = len(compact) // 2
    return compact[:mid] + "\n" + compact[mid:]


PERTURBATIONS: dict[str, Callable[[str], str]] = {
    "clean": lambda v: v,
    "zero_width": _zero_width,
    "fullwidth_digits": lambda v: v.translate(FULLWIDTH),
    "devanagari_digits": lambda v: v.translate(DEVANAGARI),
    "extra_separators": _separators,
    "line_break": _line_break,
    "lowercase": str.lower,
    "homoglyphs": lambda v: v.translate(HOMOGLYPH),
}

LABELS = {
    "clean": "Unchanged (baseline)",
    "zero_width": "Zero-width characters inside",
    "fullwidth_digits": "Full-width digits",
    "devanagari_digits": "Devanagari digits",
    "extra_separators": "Extra hyphens",
    "line_break": "Split over two lines",
    "lowercase": "Lowercase letters",
    "homoglyphs": "Look-alike letters (Cyrillic)",
}


def perturb(rec: DatasetRecord, fn: Callable[[str], str]) -> tuple[str, list[tuple[int, int, str]]]:
    """Rewrite every structured ID in the letter; return the new text and the new gold spans."""
    out, pos, gold = [], 0, []
    for e in sorted(rec.entities, key=lambda e: e.start):
        out.append(rec.text[pos : e.start])
        value = e.value if e.type.value in CONTEXT else fn(e.value)
        start = sum(len(x) for x in out)
        out.append(value)
        if e.type.value not in CONTEXT:
            gold.append((start, start + len(value), e.type.value))
        pos = e.end
    out.append(rec.text[pos:])
    return "".join(out), gold


def masked(text: str, spans: list[tuple[int, int]], gold: tuple[int, int, str]) -> bool:
    covered = [False] * len(text)
    for s, e in spans:
        for i in range(s, min(e, len(text))):
            covered[i] = True
    visible = [i for i in range(gold[0], gold[1]) if not text[i].isspace() and text[i] not in INVISIBLE]
    return all(covered[i] for i in visible)


def run(split: str, n_letters: int, systems: list[str], seed: int = 7) -> dict[str, Any]:
    recs = [r for r in load_split(split) if any(e.type.value not in CONTEXT for e in r.entities)]
    random.Random(seed).shuffle(recs)
    recs = recs[:n_letters]
    table: dict[str, dict[str, dict[str, int]]] = {}
    by_type: dict[str, dict[str, dict[str, list[int]]]] = {}
    t0 = time.perf_counter()
    for name, fn in PERTURBATIONS.items():
        table[name] = {s: {"masked": 0, "total": 0} for s in systems}
        by_type[name] = {s: {} for s in systems}
        for rec in recs:
            text, gold = perturb(rec, fn)
            norm = normalise(text)
            cache = model_det.detect(norm.text, rec.lang.value) if any(s in ("B", "C") for s in systems) else None
            for s in systems:
                spans = [norm.span(r.start, r.end) for r in raw_detect(norm.text, s, rec.lang.value, model_cache=cache)]
                for g in gold:
                    ok = masked(text, spans, g)
                    table[name][s]["total"] += 1
                    table[name][s]["masked"] += ok
                    cell = by_type[name][s].setdefault(g[2], [0, 0])
                    cell[0] += ok
                    cell[1] += 1
        print(f"  {name}: done ({time.perf_counter() - t0:.0f} s)")
    return {
        "split": split,
        "letters": len(recs),
        "systems": systems,
        "perturbations": [{"id": k, "label": LABELS[k]} for k in PERTURBATIONS],
        "masked": {
            p: {s: (v["masked"] / v["total"] if v["total"] else None) for s, v in row.items()}
            for p, row in table.items()
        },
        "counts": table,
        "by_type": by_type,
        "note": "Structured IDs only; names, addresses and dates untouched. Synthetic letters.",
    }


def to_markdown(res: dict[str, Any]) -> str:
    sy = res["systems"]
    lines = [
        f"# Adversarial robustness: {res['split']} split ({res['letters']} letters)",
        "",
        "Share of structured identifiers fully masked after rewriting them one way at a time.",
        "Names, addresses and dates are untouched. Synthetic letters only.",
        "",
        "| Perturbation | " + " | ".join(sy) + " |",
        "|---|" + "---|" * len(sy),
    ]
    for p in res["perturbations"]:
        cells = [res["masked"][p["id"]][s] for s in sy]
        lines.append(f"| {p['label']} | " + " | ".join("–" if c is None else f"{100 * c:.1f}%" for c in cells) + " |")
    n = res["counts"]["clean"][sy[0]]["total"]
    lines += ["", f"{n} identifiers per perturbation."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--letters", type=int, default=120)
    ap.add_argument("--systems", default="A,B,C")
    args = ap.parse_args()
    res = run(args.split, args.letters, [s.strip() for s in args.systems.split(",") if s.strip()])
    out = ROOT / "docs" / "results" / args.split
    out.mkdir(parents=True, exist_ok=True)
    (out / "robustness_adversarial.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    md = to_markdown(res)
    (out / "robustness_adversarial.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
