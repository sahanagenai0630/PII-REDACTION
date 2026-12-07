"""Robustness (dev spec 6): how much recall drops when letters are messier than the generator made them.

    python -m eval.robustness --split dev [--n 150] [--systems A,C]

Each perturbation changes dev letters in a controlled way and moves the gold labels with it, so the
labels stay exact. We then check how many must-mask details are still fully masked ("details hidden",
the leak view) compared with the same letters unchanged. Known weak spots are reported as they are.

Perturbations:
- lowercase          the whole letter in lower case (names lose their capitals)
- typos              two neighbouring letters swapped in about 1 word in 8 outside personal details
- split_ids          ID numbers broken by a space or a line break in the middle
- ocr_noise          0 read as O and 1 read as l inside ID numbers
- devanagari_digits  digits of ID numbers written in Devanagari (script mixing)
- spelled_digits     phone numbers written out in English words ("nine eight four ...")
- long_thread        six letters joined into one long mail thread

Counts only, never letter text. The test split is refused before G3.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import ENTITY_CLASS, EntityClass
from eval.guard import SealedSplitError, load_split
from privacy_gateway.engine.detect import detect

Gold = tuple[int, int, str]  # start, end, type


@dataclass
class Letter:
    text: str
    lang: str
    gold: list[Gold]
    touched: set[int]  # indexes into gold that the perturbation changed (all of them for whole-letter changes)


ID_TYPES = {
    "PAN", "AADHAAR", "IFSC", "PHONE_IN", "UPI", "IBAN", "DE_TAXID", "FR_NIR", "ES_DNI", "PHONE_EU",
    "CARD", "ACCOUNT_NO", "POLICY_NO", "CLAIM_NO",
}  # fmt: skip
DIGIT_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
DEVANAGARI = str.maketrans("0123456789", "०१२३४५६७८९")


def _must(rec: DatasetRecord) -> list[Gold]:
    return [(g.start, g.end, g.type.value) for g in rec.entities if ENTITY_CLASS[g.type] is EntityClass.MUST]


def _rebuild(rec: DatasetRecord, change: Callable[[str, str], str | None]) -> Letter:
    """Rewrite each gold value with `change(value, type)` (None = unchanged) and move all offsets."""
    gold = sorted(_must(rec))
    out, new_gold, touched, pos = [], [], set(), 0
    for i, (s, e, t) in enumerate(gold):
        out.append(rec.text[pos:s])
        start = sum(len(x) for x in out)
        value = rec.text[s:e]
        new = change(value, t)
        if new is not None and new != value:
            touched.add(i)
            value = new
        out.append(value)
        new_gold.append((start, start + len(value), t))
        pos = e
    out.append(rec.text[pos:])
    return Letter("".join(out), rec.lang.value, new_gold, touched)


def lowercase(rec: DatasetRecord, rng: random.Random) -> Letter:
    gold = sorted(_must(rec))
    return Letter(rec.text.lower(), rec.lang.value, gold, set(range(len(gold))))


def typos(rec: DatasetRecord, rng: random.Random) -> Letter:
    gold = sorted(_must(rec))
    inside = [False] * len(rec.text)
    for s, e, _ in gold:
        for i in range(s, e):
            inside[i] = True
    chars = list(rec.text)
    for m in re.finditer(r"[A-Za-z]{4,}", rec.text):
        if any(inside[m.start() : m.end()]) or rng.random() > 1 / 8:
            continue
        i = rng.randrange(m.start(), m.end() - 1)
        chars[i], chars[i + 1] = chars[i + 1], chars[i]  # same length: offsets unchanged
    return Letter("".join(chars), rec.lang.value, gold, set(range(len(gold))))


def split_ids(rec: DatasetRecord, rng: random.Random) -> Letter:
    def change(v: str, t: str) -> str | None:
        if t not in ID_TYPES or len(v) < 8:
            return None
        mid = len(v) // 2
        return v[:mid] + rng.choice([" ", "\n", " - "]) + v[mid:]

    return _rebuild(rec, change)


def ocr_noise(rec: DatasetRecord, rng: random.Random) -> Letter:
    def change(v: str, t: str) -> str | None:
        if t not in ID_TYPES:
            return None
        return "".join({"0": "O", "1": "l"}.get(c, c) if rng.random() < 0.5 else c for c in v)

    return _rebuild(rec, change)


def devanagari_digits(rec: DatasetRecord, rng: random.Random) -> Letter:
    return _rebuild(rec, lambda v, t: v.translate(DEVANAGARI) if t in ID_TYPES else None)


def spelled_digits(rec: DatasetRecord, rng: random.Random) -> Letter:
    def change(v: str, t: str) -> str | None:
        if t not in ("PHONE_IN", "PHONE_EU"):
            return None
        return " ".join(DIGIT_WORDS[int(c)] for c in v if c.isdigit())

    return _rebuild(rec, change)


PERTURBATIONS: dict[str, Callable[[DatasetRecord, random.Random], Letter]] = {
    "lowercase": lowercase,
    "typos": typos,
    "split_ids": split_ids,
    "ocr_noise": ocr_noise,
    "devanagari_digits": devanagari_digits,
    "spelled_digits": spelled_digits,
}


def long_threads(recs: Sequence[DatasetRecord], size: int = 6) -> list[Letter]:
    sep = "\n\n-----Original message-----\n\n"
    out = []
    for k in range(0, len(recs) - size + 1, size):
        text, gold = "", []
        for rec in recs[k : k + size]:
            if text:
                text += sep
            off = len(text)
            gold += [(s + off, e + off, t) for s, e, t in sorted(_must(rec))]
            text += rec.text
        out.append(Letter(text, recs[k].lang.value, gold, set(range(len(gold)))))
    return out


def hidden(letter: Letter, system: str) -> tuple[int, int, int, int]:
    """(all details hidden, all details, changed details hidden, changed details)."""
    spans, _ = detect(letter.text, system, letter.lang)
    covered = [False] * len(letter.text)
    for s in spans:
        for i in range(s.start, min(s.end, len(letter.text))):
            covered[i] = True
    ok = [all(covered[i] or letter.text[i].isspace() for i in range(s, e)) for s, e, _ in letter.gold]
    changed = [ok[i] for i in letter.touched]
    return sum(ok), len(ok), sum(changed), len(changed)


def _pct(a: int, b: int) -> float | None:
    return a / b if b else None


def run(recs: Sequence[DatasetRecord], systems: Sequence[str], seed: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    sets: dict[str, list[Letter]] = {"clean": [Letter(r.text, r.lang.value, sorted(_must(r)), set()) for r in recs]}
    for name, fn in PERTURBATIONS.items():
        rng = random.Random(seed)
        sets[name] = [fn(r, rng) for r in recs]
    sets["long_thread"] = long_threads(recs)
    for name, letters in sets.items():
        row: dict[str, object] = {"perturbation": name, "letters": len(letters)}
        for system in systems:
            a = b = c = d = 0
            for letter in letters:
                w, x, y, z = hidden(letter, system)
                a, b, c, d = a + w, b + x, c + y, d + z
            row[f"{system}_all"] = _pct(a, b)
            row[f"{system}_changed"] = _pct(c, d) if name != "clean" else None
            row["details"] = b
            row["changed_details"] = d
        rows.append(row)
        print(f"  {name} done", file=sys.stderr)
    return rows


def to_markdown(rows: list[dict[str, object]], systems: Sequence[str], split: str, n: int) -> str:
    def f(x: object) -> str:
        return "–" if x is None else f"{100 * float(x):.1f}%"  # type: ignore[arg-type]

    clean = rows[0]
    head = (
        "| change | letters | details changed | "
        + " | ".join(
            f"{s}: changed details hidden | {s}: all details hidden (clean {f(clean[f'{s}_all'])})" for s in systems
        )
        + " |"
    )
    lines = [
        f"# Robustness: {split} split, {n} letters",
        "",
        "Details hidden = must-mask details fully covered by a mask (the leak view). 'Changed details' are the ones "
        "the change actually touched. Synthetic letters only.",
        "",
        head,
        "|---|---|---|" + "---|---|" * len(systems),
    ]
    for r in rows[1:]:
        cells = " | ".join(f"{f(r[f'{s}_changed'])} | {f(r[f'{s}_all'])}" for s in systems)
        lines.append(f"| {r['perturbation']} | {r['letters']} | {r['changed_details']} | {cells} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="recall under messier letters")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--systems", default="A,C")
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    try:
        gold = load_split(args.split)
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    recs = list(gold)
    random.Random(args.seed).shuffle(recs)
    recs = recs[: args.n]
    systems = [s.strip() for s in args.systems.split(",") if s.strip()]
    rows = run(recs, systems, args.seed)
    out = args.out or Path("docs/results") / args.split
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(rows, systems, args.split, len(recs))
    (out / "robustness.md").write_text(md, encoding="utf-8")
    (out / "robustness.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
