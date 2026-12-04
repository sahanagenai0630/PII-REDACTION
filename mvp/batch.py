"""Many texts at once (reviews, complaints, survey answers), with a summary for the team.

Each row goes through exactly the same path as a single request (mvp/service.py): masked, checked,
held if unsure, sent with placeholders only, answer checked. Two modes:

    ai    the AI writes the sentiment (about a minute per row on a laptop CPU with Qwen3.5 2B)
    fast  the word-list method writes it (instant); detection and every privacy check still run

Jobs run one at a time in a background thread and live in memory for 24 hours.
"""

from __future__ import annotations

import csv
import io
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from mvp.service import Caller, MvpService
from mvp.tasks import MvpTask

MAX_ROWS = 500
JOB_TTL = 24 * 3600


@dataclass
class Job:
    id: str
    total: int
    mode: str
    caller: str
    created: float = field(default_factory=time.time)
    done: int = 0
    status: str = "queued"  # queued | running | done | cancelled
    rows: list[dict[str, Any]] = field(default_factory=list)
    started: float | None = None
    finished: float | None = None
    cancel: bool = False


class BatchRunner:
    def __init__(self, service: MvpService) -> None:
        self.service = service
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._queue: list[tuple[Job, list[str], Caller]] = []
        self._worker: threading.Thread | None = None

    def submit(self, texts: list[str], caller: Caller, mode: str = "fast") -> Job:
        texts = [t for t in (str(x).strip() for x in texts) if t][:MAX_ROWS]
        if not texts:
            raise ValueError("no text rows found")
        job = Job(id=str(uuid.uuid4()), total=len(texts), mode=mode, caller=caller.name)
        with self._lock:
            self._purge()
            self.jobs[job.id] = job
            self._queue.append((job, texts, caller))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, daemon=True)
                self._worker.start()
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self.jobs.get(job_id)

    def _purge(self) -> None:
        cut = time.time() - JOB_TTL
        for k in [k for k, j in self.jobs.items() if j.created < cut]:
            del self.jobs[k]

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                job, texts, caller = self._queue.pop(0)
            job.status, job.started = "running", time.time()
            for i, text in enumerate(texts):
                if job.cancel:
                    job.status = "cancelled"
                    break
                job.rows.append(self._one(i, text, caller, job.mode))
                job.done = i + 1
            if job.status == "running":
                job.status = "done"
            job.finished = time.time()

    def _one(self, i: int, text: str, caller: Caller, mode: str) -> dict[str, Any]:
        try:
            r = self.service.analyse(text, MvpTask.SENTIMENT, caller, provider="stub" if mode == "fast" else None)
        except Exception as e:  # one bad row never stops the job
            return {"row": i + 1, "status": "error", "error": type(e).__name__}
        res = r.get("result") or {}
        checks = r["trust"]["checks"]
        return {
            "row": i + 1,
            "request_id": r.get("request_id"),
            "status": r["status"],
            "masked_text": r.get("masked_text"),
            "found": len(r.get("spans") or []),
            "types": sorted({s["type"] for s in r.get("spans") or []}),
            "overall": res.get("overall"),
            "confidence": res.get("confidence"),
            "urgency": res.get("urgency"),
            "signals": res.get("signals") or [],
            "aspects": res.get("aspects") or [],
            "summary": res.get("summary"),
            "restored_summary": (r.get("restored_result") or {}).get("summary"),
            "needs_review": bool(res.get("needs_review")),
            "dropped": res.get("dropped", 0),
            "warnings": [c["id"] for c in checks if c["status"] == "warn"],
            "ms": r["timings"]["total_ms"],
        }


def summarise(job: Job) -> dict[str, Any]:
    rows = job.rows
    done = [r for r in rows if r.get("status") == "done"]
    overall = Counter(r["overall"] for r in done if r.get("overall"))
    urgency = Counter(r["urgency"] for r in done if r.get("urgency"))
    signals = Counter(s for r in done for s in r.get("signals", []))
    neg_aspects = Counter(a["aspect"] for r in done for a in r.get("aspects", []) if a.get("sentiment") == "negative")
    pos_aspects = Counter(a["aspect"] for r in done for a in r.get("aspects", []) if a.get("sentiment") == "positive")
    types = Counter(t for r in rows for t in r.get("types", []))
    urgent = sorted(
        [r for r in done if r.get("urgency") == "high"],
        key=lambda r: (-(r.get("confidence") or 0), r["row"]),
    )[:10]
    elapsed = (job.finished or time.time()) - (job.started or job.created)
    return {
        "rows": len(rows),
        "analysed": len(done),
        "held": sum(r.get("status") == "held" for r in rows),
        "blocked": sum(r.get("status") == "blocked" for r in rows),
        "errors": sum(r.get("status") == "error" for r in rows),
        "overall": dict(overall),
        "urgency": dict(urgency),
        "signals": dict(signals.most_common()),
        "top_negative_topics": neg_aspects.most_common(5),
        "top_positive_topics": pos_aspects.most_common(5),
        "personal_data_found": dict(types.most_common()),
        "values_masked": sum(r.get("found", 0) for r in rows),
        "needs_review": sum(bool(r.get("needs_review")) for r in done),
        "dropped_judgements": sum(r.get("dropped", 0) for r in done),
        "urgent_rows": [r["row"] for r in urgent],
        "seconds": round(elapsed, 1),
        "avg_ms_per_row": round(sum(r.get("ms", 0) for r in rows) / max(1, len(rows)), 1),
    }


def export_csv(job: Job) -> str:
    """Masked results only: never the original text or a restored value."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "row",
            "status",
            "overall",
            "confidence",
            "urgency",
            "signals",
            "negative_topics",
            "positive_topics",
            "needs_review",
            "personal_data_masked",
            "masked_text",
        ]
    )
    for r in job.rows:
        asp = r.get("aspects") or []
        w.writerow(
            [
                r["row"],
                r.get("status"),
                r.get("overall") or "",
                r.get("confidence") or "",
                r.get("urgency") or "",
                ";".join(r.get("signals") or []),
                ";".join(a["aspect"] for a in asp if a.get("sentiment") == "negative"),
                ";".join(a["aspect"] for a in asp if a.get("sentiment") == "positive"),
                "yes" if r.get("needs_review") else "",
                r.get("found", 0),
                r.get("masked_text") or "",
            ]
        )
    return buf.getvalue()
