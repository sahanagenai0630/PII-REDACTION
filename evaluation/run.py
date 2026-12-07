"""Evaluate systems A (rules), B (model), C (hybrid) on a dataset split.

    uv run python -m evaluation.run --split dev
    uv run python -m evaluation.run --split test     # the sealed split: run once, don't tune after

Writes docs/results/<split>_results.json and docs/results/<split>_results.md.

Metrics (per entity type and per language, never one average):
  masked recall   gold entity fully covered by any masked span (any type) -> "not leaked"   [PRIMARY]
  typed recall    gold entity overlapped by a predicted span of the same type (lenient)
  strict recall   exact offsets + type
  char recall     share of sensitive (non-space) characters masked
  precision       predicted spans that overlap some gold entity
  doc leak rate   share of letters with at least one must-mask entity not fully masked
Masked recall gets a bootstrap 95% CI over letters. Cells with < 50 entities are flagged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from collections import defaultdict
from pathlib import Path

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.entities import MUST_MASK, EntityType
from privacy_gateway.contracts.span import Source, Span
from eval.guard import assert_path_allowed, assert_split_allowed
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import SYSTEMS, raw_detect

MUST = {t.value for t in MUST_MASK}
ROOT = Path(__file__).resolve().parent.parent


def load(split: str, limit: int | None = None) -> list[DatasetRecord]:
    # The test split is sealed until G3 (hard rule 2): refused unless ALLOW_TEST_SPLIT=G3 and G2 is passed.
    assert_split_allowed(split)
    path = ROOT / "data" / "splits" / f"{split}.jsonl"
    assert_path_allowed(path)
    recs = [DatasetRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return recs[:limit] if limit else recs


def _mask_array(n: int, spans) -> list[bool]:
    m = [False] * n
    for s in spans:
        for i in range(s.start, min(s.end, n)):
            m[i] = True
    return m


def score_doc(rec: DatasetRecord, pred) -> dict:
    text = rec.text
    mask = _mask_array(len(text), pred)
    ents = []
    for g in rec.entities:
        chars = [i for i in range(g.start, g.end) if not text[i].isspace()]
        covered = sum(mask[i] for i in chars)
        typed = any(p.type == g.type and p.start < g.end and g.start < p.end for p in pred)
        strict = any(p.type == g.type and p.start == g.start and p.end == g.end for p in pred)
        ents.append(
            {
                "type": g.type.value,
                "masked": covered == len(chars),
                "typed": typed,
                "strict": strict,
                "chars": len(chars),
                "covered": covered,
            }
        )
    preds = [{"type": p.type, "tp": any(p.start < g.end and g.start < p.end for g in rec.entities)} for p in pred]
    leak = any(e["type"] in MUST and not e["masked"] for e in ents)
    return {"ents": ents, "preds": preds, "leak": leak}


def _ci(doc_scores: list[dict], etype: str | None, rng: random.Random, n_boot: int = 300) -> tuple[float, float]:
    per_doc = []
    for d in doc_scores:
        es = [e for e in d["ents"] if etype is None or e["type"] == etype]
        if es:
            per_doc.append((sum(e["masked"] for e in es), len(es)))
    if not per_doc:
        return (0.0, 0.0)
    vals = []
    for _ in range(n_boot):
        sample = [per_doc[rng.randrange(len(per_doc))] for _ in per_doc]
        tot = sum(n for _, n in sample)
        vals.append(sum(k for k, _ in sample) / tot if tot else 0.0)
    vals.sort()
    return (vals[int(0.025 * n_boot)], vals[int(0.975 * n_boot) - 1])


def aggregate(recs: list[DatasetRecord], doc_scores: list[dict], rng: random.Random) -> dict:
    by_type: dict[str, dict] = defaultdict(
        lambda: {"n": 0, "masked": 0, "typed": 0, "strict": 0, "chars": 0, "covered": 0}
    )
    for d in doc_scores:
        for e in d["ents"]:
            t = by_type[e["type"]]
            t["n"] += 1
            for k in ("masked", "typed", "strict"):
                t[k] += e[k]
            t["chars"] += e["chars"]
            t["covered"] += e["covered"]
    types = {}
    for et, t in sorted(by_type.items()):
        lo, hi = _ci(doc_scores, et, rng)
        types[et] = {
            "n": t["n"],
            "masked_recall": t["masked"] / t["n"],
            "masked_ci": [lo, hi],
            "typed_recall": t["typed"] / t["n"],
            "strict_recall": t["strict"] / t["n"],
            "char_recall": t["covered"] / t["chars"] if t["chars"] else 0.0,
            "low_confidence": t["n"] < 50,
        }
    preds = [p for d in doc_scores for p in d["preds"]]
    pred_by_type: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for p in preds:
        pred_by_type[p["type"]][0] += p["tp"]
        pred_by_type[p["type"]][1] += 1
    for et, (tp, n) in pred_by_type.items():
        types.setdefault(et, {"n": 0})["precision"] = tp / n if n else None
    all_e = [e for d in doc_scores for e in d["ents"]]
    must_e = [e for e in all_e if e["type"] in MUST]
    by_lang: dict[str, dict] = defaultdict(
        lambda: {"n": 0, "masked": 0, "name_n": 0, "name_masked": 0, "docs": 0, "leaks": 0}
    )
    for rec, d in zip(recs, doc_scores):
        bl = by_lang[rec.lang.value]
        bl["docs"] += 1
        bl["leaks"] += d["leak"]
        for e in d["ents"]:
            bl["n"] += 1
            bl["masked"] += e["masked"]
            if e["type"] == "NAME":
                bl["name_n"] += 1
                bl["name_masked"] += e["masked"]
    langs = {
        lg: {
            "n": v["n"],
            "masked_recall": v["masked"] / v["n"] if v["n"] else 0.0,
            "name_recall": v["name_masked"] / v["name_n"] if v["name_n"] else None,
            "doc_leak_rate": v["leaks"] / v["docs"],
            "docs": v["docs"],
        }
        for lg, v in sorted(by_lang.items())
    }
    hard = [d for rec, d in zip(recs, doc_scores) if "hard" in rec.hard_case_tags]
    hard_e = [e for d in hard for e in d["ents"]]
    lo, hi = _ci(doc_scores, None, rng)
    return {
        "overall": {
            "entities": len(all_e),
            "masked_recall": sum(e["masked"] for e in all_e) / len(all_e),
            "masked_ci": [lo, hi],
            "must_mask_recall": sum(e["masked"] for e in must_e) / len(must_e),
            "char_recall": sum(e["covered"] for e in all_e) / sum(e["chars"] for e in all_e),
            "precision": sum(p["tp"] for p in preds) / len(preds) if preds else 0.0,
            "predicted_spans": len(preds),
            "doc_leak_rate": sum(d["leak"] for d in doc_scores) / len(doc_scores),
            "hard_case_masked_recall": sum(e["masked"] for e in hard_e) / len(hard_e) if hard_e else None,
        },
        "by_type": types,
        "by_lang": langs,
    }


def run(split: str, limit: int | None = None, systems: tuple[str, ...] = SYSTEMS, examples: int = 25) -> dict:
    from privacy_gateway.engine.normalise import normalise

    recs = load(split, limit)
    rng = random.Random(7)
    per_system: dict[str, list[dict]] = {s: [] for s in systems}
    latency: dict[str, float] = {s: 0.0 for s in systems}
    misses: dict[str, list[dict]] = {s: [] for s in systems}
    predictions: dict[str, list[dict]] = {s: [] for s in systems}
    for i, rec in enumerate(recs):
        norm = normalise(rec.text)
        model_cache = None
        model_ms = 0.0
        if "B" in systems or "C" in systems:
            t0 = time.perf_counter()
            model_cache = model_det.detect(norm.text, rec.lang.value)
            model_ms = (time.perf_counter() - t0) * 1000
        for s in systems:
            t0 = time.perf_counter()
            raw = raw_detect(norm.text, s, rec.lang.value, model_cache=model_cache)
            ms = (time.perf_counter() - t0) * 1000 + (model_ms if s != "A" else 0.0)
            latency[s] += ms
            spans = []
            for r in raw:
                a, b = norm.span(r.start, r.end)
                r.start, r.end = a, b
                spans.append(r)
            d = score_doc(rec, spans)
            per_system[s].append(d)
            predictions[s].append({"doc_id": rec.doc_id, "spans": [_contract_span(rec, r) for r in spans]})
            for g, e in zip(rec.entities, d["ents"]):
                if not e["masked"] and len(misses[s]) < examples:
                    ctx_s, ctx_e = max(0, g.start - 30), min(len(rec.text), g.end + 30)
                    misses[s].append(
                        {
                            "doc_id": rec.doc_id,
                            "lang": rec.lang.value,
                            "type": g.type.value,
                            "value": g.value,
                            "context": rec.text[ctx_s:ctx_e],
                        }
                    )
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(recs)} letters")
    sha = hashlib.sha256((ROOT / "data" / "splits" / f"{split}.jsonl").read_bytes()).hexdigest()
    result = {
        "split": split,
        "letters": len(recs),
        "dataset_sha256": sha,
        "model": model_det.MODEL_ID,
        "model_threshold": model_det.THRESHOLD,
        "hardware": _hardware(),
        "systems": {},
    }
    for s in systems:
        agg = aggregate(recs, per_system[s], rng)
        agg["latency_ms_per_letter"] = latency[s] / len(recs)
        agg["misses"] = misses[s]
        result["systems"][s] = agg
    result["_predictions"] = predictions
    return result


def _contract_span(rec: DatasetRecord, r) -> dict:
    """A detected span in the shared Span format (privacy_gateway/contracts/span.py), for eval.report."""
    return Span(
        start=r.start,
        end=r.end,
        type=EntityType(r.type),
        text=rec.text[r.start : r.end],
        source={"rule": Source.RULE, "llm": Source.LLM}.get(r.source, Source.MODEL),
        score=round(min(max(r.score, 0.0), 1.0), 3),
        lang=rec.lang,
        validated=r.validated if r.source == "rule" else None,
    ).model_dump(mode="json")


def write_predictions(split: str, predictions: dict[str, list[dict]]) -> Path:
    """runs/<split>/<SYSTEM>.jsonl, one letter per line: the input of `python -m eval.report`."""
    out = ROOT / "runs" / split
    out.mkdir(parents=True, exist_ok=True)
    for system, rows in predictions.items():
        with (out / f"{system}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return out


def _hardware() -> str:
    import os
    import platform

    cpu = platform.processor() or platform.machine()
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return f"{cpu}, {os.cpu_count()} threads, CPU only"


def pct(x: float | None) -> str:
    return "—" if x is None else f"{100 * x:.1f}%"


def to_markdown(res: dict) -> str:
    sy = res["systems"]
    names = {"A": "A · Rules", "B": "B · Model", "C": "C · Hybrid", "D": "D · Hybrid + LLM check"}
    lines = [
        f"# Results: {res['split']} split ({res['letters']} synthetic letters)",
        "",
        f"Dataset sha256 `{res['dataset_sha256'][:16]}…` · model `{res['model']}` (threshold {res['model_threshold']}) · {res['hardware']}",
        "",
        "**Masked recall** = the gold value is fully covered by a placeholder (any type), i.e. it did not leak. "
        "Typed recall also requires the right entity type. Synthetic data only: not representative of real traffic.",
        "",
        "## Overall",
        "",
        "| Metric | " + " | ".join(names[s] for s in sy) + " |",
        "|---|" + "---|" * len(sy),
    ]
    rows = [
        ("Masked recall (all entities)", "masked_recall"),
        ("Must-mask recall", "must_mask_recall"),
        ("Character recall", "char_recall"),
        ("Precision", "precision"),
        ("Letters with a leak", "doc_leak_rate"),
        ("Hard-case recall", "hard_case_masked_recall"),
    ]
    for label, key in rows:
        lines.append(f"| {label} | " + " | ".join(pct(sy[s]["overall"][key]) for s in sy) + " |")
    lines.append(
        "| Latency per letter (CPU) | " + " | ".join(f"{sy[s]['latency_ms_per_letter']:.0f} ms" for s in sy) + " |"
    )
    lines += ["", "## Masked recall by identifier type (95% bootstrap CI)", ""]
    lines.append("| Type | n | " + " | ".join(names[s] for s in sy) + " | Typed recall (C) | Precision (C) |")
    lines.append("|---|---|" + "---|" * len(sy) + "---|---|")
    first = next(iter(sy))
    for et, info in sy[first]["by_type"].items():
        if not info.get("n"):
            continue
        cells = []
        for s in sy:
            t = sy[s]["by_type"][et]
            cells.append(f"{pct(t['masked_recall'])} ({100 * t['masked_ci'][0]:.0f}–{100 * t['masked_ci'][1]:.0f})")
        c = sy.get("C", sy[first])["by_type"][et]
        flag = " ⚠" if info["low_confidence"] else ""
        lines.append(
            f"| {et}{flag} | {info['n']} | "
            + " | ".join(cells)
            + f" | {pct(c['typed_recall'])} | {pct(c.get('precision'))} |"
        )
    lines += ["", "⚠ fewer than 50 entities: low confidence.", "", "## By language", ""]
    lines.append("| Language | Letters | " + " | ".join(f"{names[s]} recall / names / leak" for s in sy) + " |")
    lines.append("|---|---|" + "---|" * len(sy))
    for lg, info in sy[first]["by_lang"].items():
        cells = [
            f"{pct(sy[s]['by_lang'][lg]['masked_recall'])} / {pct(sy[s]['by_lang'][lg]['name_recall'])} / {pct(sy[s]['by_lang'][lg]['doc_leak_rate'])}"
            for s in sy
        ]
        lines.append(f"| {lg} | {info['docs']} | " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["train", "dev", "test"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--systems", default="ABC")
    args = ap.parse_args()
    res = run(args.split, args.limit, tuple(args.systems))
    predictions = res.pop("_predictions")
    if not args.limit:
        print(f"predictions written to {write_predictions(args.split, predictions)}")
    out = ROOT / "docs" / "results"
    out.mkdir(parents=True, exist_ok=True)
    suffix = "" if not args.limit else f"_n{args.limit}"
    (out / f"{args.split}_results{suffix}.json").write_text(
        json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    md = to_markdown(res)
    (out / f"{args.split}_results{suffix}.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
