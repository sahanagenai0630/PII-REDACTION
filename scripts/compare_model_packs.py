"""Release check for a model pack: does it detect what the evaluated PyTorch model detects?

    HF_HUB_OFFLINE=1 uv run python scripts/compare_model_packs.py            # dev split, all packs
    HF_HUB_OFFLINE=1 uv run python scripts/compare_model_packs.py --packs fp16

For the PyTorch model and each pack in models/packs/ it runs the detector over a split and reports,
for system B (model only) and system C (hybrid): character recall and lenient precision per pass-mark
group (configs/thresholds.yaml), the model spans that differ from PyTorch, and seconds per letter.
Writes runs/model_packs/<split>.json. It never reads the sealed test split (eval/guard.py refuses).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.pass_marks import OVERALL_PRECISION_FLOOR, PASS_MARKS  # noqa: E402
from evaluation.run import aggregate, load, score_doc  # noqa: E402
from privacy_gateway.engine import model as model_det  # noqa: E402
from privacy_gateway.engine.detect import raw_detect  # noqa: E402
from privacy_gateway.engine.normalise import normalise  # noqa: E402

GROUPS = {
    "checksum_ids": {"PAN", "AADHAAR", "IBAN", "CARD", "DE_TAXID", "FR_NIR", "ES_DNI"},
    "other_structured": {"PHONE_IN", "PHONE_EU", "EMAIL", "IFSC", "UPI", "ACCOUNT_NO", "POLICY_NO", "CLAIM_NO"},
    "dob": {"DOB"},
    "name": {"NAME"},
    "address": {"ADDRESS"},
}


def load_backend(name: str):
    if name == "torch":
        from gliner import GLiNER

        m = GLiNER.from_pretrained(model_det.MODEL_ID)
        m.eval()
        return m
    from privacy_gateway.engine.onnx_ner import OnnxNer

    return OnnxNer(ROOT / "models" / "packs" / f"gliner-multi-pii-v1-{name}")


def groups(doc_scores: list[dict]) -> dict:
    out = {}
    for g, types in GROUPS.items():
        ents = [e for d in doc_scores for e in d["ents"] if e["type"] in types]
        preds = [p for d in doc_scores for p in d["preds"] if p["type"] in types]
        mark = PASS_MARKS[g]
        recall = sum(e["covered"] for e in ents) / max(1, sum(e["chars"] for e in ents))
        precision = sum(p["tp"] for p in preds) / len(preds) if preds else None
        out[g] = {
            "n": len(ents),
            "char_recall": recall,
            "precision": precision,
            "passes": recall >= mark.recall and (precision is None or precision >= mark.precision_floor),
        }
    return out


def run_backend(name: str, recs) -> dict:
    model_det._model = load_backend(name)
    spans_by_doc, scores = [], {"B": [], "C": []}
    seconds = 0.0
    for rec in recs:
        norm = normalise(rec.text)
        t0 = time.perf_counter()
        cache = model_det.detect(norm.text, rec.lang.value)
        seconds += time.perf_counter() - t0
        spans_by_doc.append({(s.start, s.end, s.type) for s in cache})
        for system in ("B", "C"):
            raw = raw_detect(norm.text, system, rec.lang.value, model_cache=[type(s)(**vars(s)) for s in cache])
            for r in raw:
                r.start, r.end = norm.span(r.start, r.end)
            scores[system].append(score_doc(rec, raw))
    result: dict = {"seconds_per_letter": seconds / len(recs), "_spans": spans_by_doc}
    for system in ("B", "C"):
        agg = aggregate(recs, scores[system], random.Random(7))["overall"]
        result[system] = {
            "char_recall": agg["char_recall"],
            "precision": agg["precision"],
            "precision_ok": agg["precision"] >= OVERALL_PRECISION_FLOOR,
            "doc_leak_rate": agg["doc_leak_rate"],
            "groups": groups(scores[system]),
        }
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--packs", nargs="*", default=["fp32", "fp16", "compact"])
    args = ap.parse_args()

    recs = load(args.split, args.limit)
    results = {}
    for name in ["torch", *args.packs]:
        results[name] = run_backend(name, recs)
        print(f"{name}: done, {results[name]['seconds_per_letter']:.2f} s/letter", flush=True)
    ref = results["torch"]["_spans"]
    for name, r in results.items():
        got = r.pop("_spans")
        r["model_spans"] = sum(len(s) for s in got)
        r["spans_missing_vs_torch"] = sum(len(a - b) for a, b in zip(ref, got))
        r["spans_extra_vs_torch"] = sum(len(b - a) for a, b in zip(ref, got))
        r["letters_identical_to_torch"] = sum(a == b for a, b in zip(ref, got))

    out = ROOT / "runs" / "model_packs"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.split}.json").write_text(
        json.dumps({"split": args.split, "letters": len(recs), "results": results}, indent=2), encoding="utf-8"
    )
    for name, r in results.items():
        print(
            f"\n{name}: {r['seconds_per_letter']:.2f} s/letter, {r['model_spans']} model spans, "
            f"{r['letters_identical_to_torch']}/{len(recs)} letters identical to torch "
            f"(-{r['spans_missing_vs_torch']} +{r['spans_extra_vs_torch']})"
        )
        for system in ("B", "C"):
            s = r[system]
            print(
                f"  {system}: char recall {s['char_recall']:.4f}  precision {s['precision']:.4f}  leak rate {s['doc_leak_rate']:.4f}"
            )
            for g, v in s["groups"].items():
                p = "-" if v["precision"] is None else f"{v['precision']:.4f}"
                print(
                    f"     {g:17s} n={v['n']:4d}  recall {v['char_recall']:.4f}  precision {p}  {'pass' if v['passes'] else 'FAIL'}"
                )


if __name__ == "__main__":
    main()
