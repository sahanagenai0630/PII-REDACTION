"""Speed and footprint (dev spec 6, performance): time per letter, throughput, memory, model size.

    python -m eval.benchmark --split dev [--n 100] [--n-d 25]

Times the full masking step a letter goes through before anything can be sent: normalise, detect,
replace with placeholders, hold decision. One letter at a time on this machine (CPU), after a warm-up.
System D calls the local LLM for each unsure detail, so it runs on fewer letters (--n-d).
Reports median (p50) and slowest 5% (p95) per letter, letters per second, peak process memory, and the
size of the detector model and the local LLM. Counts and timings only; the test split is refused.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from privacy_gateway.contracts.span import Lang
from eval.guard import SealedSplitError, load_split
from privacy_gateway.engine import llm
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import detect
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.tokenise import redact


def peak_memory_mb() -> float | None:
    """Peak resident memory of this process, in MB (Windows working set or Unix max RSS)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            c = Counters()
            c.cb = ctypes.sizeof(c)
            kernel32 = ctypes.WinDLL("kernel32")
            psapi = ctypes.WinDLL("psapi")
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE  # a 64-bit pseudo-handle; the default int truncates it
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return float(c.PeakWorkingSetSize) / 2**20
            return None
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss / 2**20 if sys.platform == "darwin" else rss / 2**10
    except Exception:  # memory is a nice-to-have; never fail the benchmark on it
        return None


def model_size_mb() -> float | None:
    """Size on disk of the detector model in the Hugging Face cache."""
    root = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    folder = root / ("models--" + model_det.MODEL_ID.replace("/", "--")) / "blobs"
    if not folder.is_dir():
        return None
    return sum(f.stat().st_size for f in folder.iterdir() if f.is_file()) / 2**20


def llm_size_mb() -> tuple[str | None, float | None]:
    tags = llm._get(f"{llm.OLLAMA_URL}/api/tags")
    name = llm.ollama_model()
    for m in (tags or {}).get("models", []):
        if m.get("name") == name and isinstance(m.get("size"), int):
            return name, m["size"] / 2**20
    return name, None


def _pct(xs: list[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def time_system(texts: list[tuple[str, str]], system: str) -> dict[str, Any]:
    for text, lang in texts[:3]:  # warm-up: model loaded, caches filled
        detect(text, system, lang)
    times = []
    t_all = time.perf_counter()
    for text, lang in texts:
        t0 = time.perf_counter()
        spans, _ = detect(text, system, lang)
        red = redact(text, spans)
        decide(spans, red.redacted_text, Lang(lang))
        times.append((time.perf_counter() - t0) * 1000)
    wall = time.perf_counter() - t_all
    return {
        "system": system,
        "letters": len(times),
        "p50_ms": round(_pct(times, 0.50), 1),
        "p95_ms": round(_pct(times, 0.95), 1),
        "mean_ms": round(sum(times) / len(times), 1),
        "letters_per_second": round(len(times) / wall, 2),
    }


def to_markdown(rows: list[dict[str, Any]], info: dict[str, Any]) -> str:
    lines = [
        f"# Speed and footprint: {info['split']} split",
        "",
        f"Hardware: {info['hardware']}. One letter at a time, CPU only, after a warm-up. Time = normalise, detect, "
        "placeholders and hold decision (the step before anything can be sent). The LLM reply itself is not included.",
        "",
        "| system | letters | median per letter | slowest 5% | mean | letters per second |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['system']} | {r['letters']} | {r['p50_ms']:.0f} ms | {r['p95_ms']:.0f} ms | {r['mean_ms']:.0f} ms | {r['letters_per_second']} |"
        )
    mem = info.get("peak_memory_mb")
    lines += [
        "",
        "| footprint | |",
        "|---|---|",
        f"| Peak memory of the detection process (model loaded) | {mem:.0f} MB |"
        if mem
        else "| Peak memory | not available |",
        f"| Detector model on disk ({info['model_id']}) | {info['model_mb']:.0f} MB |"
        if info.get("model_mb")
        else "| Detector model on disk | not found |",
        f"| Local LLM on disk ({info['llm_name']}) | {info['llm_mb']:.0f} MB |"
        if info.get("llm_mb")
        else "| Local LLM | not found |",
        "",
        "GPU: not measured (none on this machine).",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="speed and footprint of the masking step")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--n-d", type=int, default=25)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    try:
        gold = load_split(args.split)
    except SealedSplitError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    texts = [(r.text, r.lang.value) for r in gold[: args.n]]
    rows = [time_system(texts, s) for s in ("A", "B", "C")]
    rows.append(time_system(texts[: args.n_d], "D"))
    name, size = llm_size_mb()
    info = {
        "split": args.split,
        "hardware": f"{platform.processor() or platform.machine()}, {os.cpu_count()} threads, {platform.system()}",
        "peak_memory_mb": peak_memory_mb(),
        "model_id": model_det.MODEL_ID,
        "model_mb": model_size_mb(),
        "llm_name": name,
        "llm_mb": size,
    }
    out = args.out or Path("docs/results") / args.split
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(rows, info)
    (out / "speed.md").write_text(md, encoding="utf-8")
    (out / "speed.json").write_text(json.dumps({"rows": rows, **info}, indent=1), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
