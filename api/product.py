"""Product endpoints around the contract API: demo info, sample letters, dev results, review queue.

These sit next to the shared contract endpoints (docs/project_brief.md 6.3) and do not change them.

- GET  /demo/info      which LLM and model are live, which systems are built, who the caller is
- GET  /demo/session   demo keys for the two demo roles; only with DEMO_MODE=true and only from localhost
                       (or from the edge proxy named by DEMO_SESSION_PROXY_HOST)
- GET  /demo/samples   synthetic demo letters
- GET  /demo/results   evaluation results: practice (dev) letters in full, plus the final test run (G3, 1 Dec)
- GET  /review/queue   held letters waiting for a human (restore role: the reviewer sees the original)
- GET  /review/stats   held / approved / rejected counts
- POST /review/{id}    approve | reject | unmask | mark_missed, each written to the review audit

The review audit keeps who, when, which action and which entity type. Never a value (docs/project_brief.md 6.5).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from api.auth import Caller
from api.deps import ApiError, CallerDep
from api.pipeline_adapter import HeldLetter, PipelineDetector, PipelineProxy
from api.safe_log import safe_log
from privacy_gateway.contracts import Task
from privacy_gateway.contracts.api import RedactedSpan
from privacy_gateway.contracts.entities import MASKED, EntityType
from privacy_gateway.contracts.span import Source, Span
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.hold import leftover_scan
from privacy_gateway.engine.tokenise import redact, restore

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "app" / "static" / "samples.json"
DEV_RESULTS = ROOT / "docs" / "results" / "dev_results.json"
DEV_REPORT = ROOT / "docs" / "results" / "dev" / "report.json"
TEST_RESULTS = ROOT / "docs" / "results" / "test_results.json"
TEST_PRIVACY = ROOT / "docs" / "results" / "test" / "privacy_careful.json"
LLM_INFO_TTL = 15.0  # seconds the live-LLM description is reused by /demo/info
LLM_INFO_WAIT = 3.0  # longest a refresh may take before the last known description is used
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


async def _is_proxy(host: str) -> bool:
    """True if `host` is an address of DEMO_SESSION_PROXY_HOST (the edge proxy). Unset: nobody is the proxy."""
    name = os.environ.get("DEMO_SESSION_PROXY_HOST", "").strip()
    if not name or not host:
        return False
    try:
        _, _, addrs = await asyncio.to_thread(socket.gethostbyname_ex, name)
    except OSError:
        return False
    return host in addrs


@dataclass(frozen=True)
class ReviewAuditRow:
    """One row of review_audit (docs/project_brief.md 6.5): never the value."""

    request_id: str
    reviewer: str
    at: float
    action: str
    span_type: str | None


class ReviewAction(BaseModel):
    action: Literal["approve", "reject", "unmask", "mark_missed"]
    task: Task = Task.DRAFT_REPLY
    span_index: int | None = Field(default=None, ge=0, description="unmask: which span to remove")
    start: int | None = Field(default=None, ge=0, description="mark_missed: start offset in the original")
    end: int | None = Field(default=None, ge=1, description="mark_missed: end offset (exclusive)")
    type: EntityType | None = Field(default=None, description="mark_missed: entity type")


def held_view(item: HeldLetter) -> dict[str, Any]:
    return {
        "request_id": str(item.request_id),
        "system": item.system.value,
        "lang": item.lang.value,
        "created_at": item.created_at,
        "status": item.status,
        "reasons": [r.value for r in item.reasons],
        "leftovers": item.leftovers,
        "text": item.text,
        "redacted_text": item.redacted_text,
        "spans": [s.model_dump(mode="json") for s in item.spans],
    }


def build_router(
    detector: PipelineDetector,
    proxy: PipelineProxy,
) -> APIRouter:
    router = APIRouter()
    review_audit: list[ReviewAuditRow] = []

    def need_restore(c: Caller) -> None:
        if not c.can_restore:
            raise ApiError(403, "restore_role_required", "this needs the restore role")

    # Which LLM is live. Probing it costs seconds (a refused port takes about 2 s on Windows) and much more
    # while the local LLM is writing a reply on CPU, which made the UI's status panel say "offline" mid-demo
    # (1 Dec). So the answer is kept for LLM_INFO_TTL seconds, and a refresh may take at most LLM_INFO_WAIT
    # seconds before the last known answer is returned instead. The first answer is always waited for.
    llm_info: dict[str, Any] = {"at": 0.0, "value": None}

    async def live_llm() -> dict[str, str]:
        now = time.monotonic()
        cached = llm_info["value"]
        if cached is not None and now - llm_info["at"] < LLM_INFO_TTL:
            return cached  # type: ignore[no-any-return]
        try:
            value = await asyncio.wait_for(proxy.describe(), timeout=LLM_INFO_WAIT if cached is not None else None)
        except TimeoutError:
            return cached  # type: ignore[no-any-return]
        llm_info.update(at=time.monotonic(), value=value)
        return value

    @router.get("/demo/info")
    async def info(c: CallerDep) -> dict[str, Any]:
        llm = await live_llm()
        return {
            "llm": llm,
            "model": {"id": model_det.MODEL_ID, "loaded": model_det.is_loaded(), "threshold": model_det.THRESHOLD},
            "systems": {"built": ["A", "B", "C", "D"], "planned": ["BLLM"]},
            "caller": {"name": c.name, "role": c.role.value},
            "synthetic_only": os.environ.get("SYNTHETIC_ONLY", "").lower() == "true",
            "review": detector.queue.counts(),
        }

    @router.get("/demo/session")
    async def session(request: Request) -> dict[str, str]:
        host = request.client.host if request.client else ""
        # Behind the Docker proxy every request comes from the proxy's container address, never localhost.
        # DEMO_SESSION_BEHIND_PROXY=true accepts that, but only from the proxy itself (DEMO_SESSION_PROXY_HOST,
        # resolved on each call), so another container on the `core` network cannot fetch the keys directly.
        # nginx in turn passes /demo/session only from the host's own loopback (deploy/nginx.conf).
        behind_proxy = os.environ.get("DEMO_SESSION_BEHIND_PROXY", "").lower() == "true" and await _is_proxy(host)
        if os.environ.get("DEMO_MODE", "").lower() != "true" or (host not in _LOCAL_HOSTS and not behind_proxy):
            raise ApiError(404, "not_found", "request not accepted")
        return {
            "officer": os.environ.get("DEMO_OFFICER_KEY", ""),
            "viewer": os.environ.get("DEMO_VIEWER_KEY", ""),
        }

    @router.get("/demo/samples")
    async def samples() -> list[dict[str, Any]]:
        data: list[dict[str, Any]] = json.loads(SAMPLES.read_text(encoding="utf-8"))
        return data

    @router.get("/demo/results")
    async def results() -> dict[str, Any]:
        out: dict[str, Any] = {"split": "dev", "test": "scored once on 1 December (G3)"}
        if TEST_RESULTS.exists():
            out["test_summary"] = json.loads(TEST_RESULTS.read_text(encoding="utf-8"))
        if TEST_PRIVACY.exists():
            out["test_privacy"] = json.loads(TEST_PRIVACY.read_text(encoding="utf-8"))["rows"]
        if DEV_RESULTS.exists():
            out["summary"] = json.loads(DEV_RESULTS.read_text(encoding="utf-8"))
        if DEV_REPORT.exists():
            out["report"] = json.loads(DEV_REPORT.read_text(encoding="utf-8"))
        privacy = DEV_REPORT.parent / "privacy_run.json"
        if privacy.exists():
            out["privacy"] = json.loads(privacy.read_text(encoding="utf-8"))
        curves = {}
        for f in sorted(DEV_REPORT.parent.glob("review_curve_*.json")):
            curves[f.stem.removeprefix("review_curve_")] = json.loads(f.read_text(encoding="utf-8"))
        if curves:
            out["review_curves"] = curves
        for key, name in (
            ("roundtrip", "roundtrip_C.json"),
            ("speed", "speed.json"),
            ("robustness", "robustness.json"),
            ("robustness_adversarial", "robustness_adversarial.json"),
        ):
            f = DEV_REPORT.parent / name
            if f.exists():
                out[key] = json.loads(f.read_text(encoding="utf-8"))
        return out

    @router.get("/review/queue")
    async def queue(c: CallerDep) -> list[dict[str, Any]]:
        need_restore(c)
        return [held_view(i) for i in detector.queue.pending()]

    @router.get("/review/stats")
    async def stats() -> dict[str, int]:
        return detector.queue.counts()

    @router.post("/review/{request_id}")
    async def act(request_id: UUID, body: ReviewAction, c: CallerDep) -> dict[str, Any]:
        need_restore(c)
        item = detector.queue.get(request_id)
        if item is None or item.status != "held":
            raise ApiError(404, "not_held", "no held letter with this request id")
        span_type: str | None = None

        if body.action in ("unmask", "mark_missed"):
            spans: list[Span] = [Span(**s.model_dump(exclude={"placeholder"})) for s in item.spans]
            if body.action == "unmask":
                if body.span_index is None or body.span_index >= len(spans):
                    raise ApiError(422, "invalid_request", "span_index: out of range")
                span_type = spans[body.span_index].type.value
                del spans[body.span_index]
            else:
                if body.start is None or body.end is None or body.type is None or body.type not in MASKED:
                    raise ApiError(422, "invalid_request", "mark_missed needs start, end and a masked type")
                if not body.start < body.end <= len(item.text):
                    raise ApiError(422, "invalid_request", "start/end: out of range")
                span_type = body.type.value
                spans = [s for s in spans if s.end <= body.start or s.start >= body.end]
                spans.append(
                    Span(
                        start=body.start,
                        end=body.end,
                        type=body.type,
                        text=item.text[body.start : body.end],
                        source=Source.GOLD,  # marked by a human reviewer (gold spans carry no score)
                        score=None,
                        lang=item.lang,
                        validated=None,
                    )
                )
            red = redact(item.text, spans)
            detector.vault.put(red.mapping, str(item.request_id))
            item.spans = [
                RedactedSpan(**s.model_dump(), placeholder=tok)
                for s, tok in zip(sorted(spans, key=lambda x: x.start), red.span_tokens, strict=True)
            ]
            item.redacted_text = red.redacted_text
            item.leftovers = leftover_scan(red.redacted_text)

        review_audit.append(ReviewAuditRow(str(item.request_id), c.name, time.time(), body.action, span_type))
        safe_log("review", request_id=item.request_id, caller=c.name, code=body.action)

        if body.action == "reject":
            item.status = "rejected"
            return {"status": "rejected"}
        if body.action in ("unmask", "mark_missed"):
            return {"status": "held", "letter": held_view(item)}

        # approve: the reviewed, redacted letter goes out; the reply is restored for the reviewer
        reply = await proxy.complete(item.request_id, item.redacted_text, body.task)
        mapping = detector.vault.get(str(item.request_id)) or {}
        r = restore(reply, mapping)
        item.status = "approved"
        return {
            "status": "approved",
            "llm_reply": reply,
            "provider": proxy.last_provider,
            "restored_text": r.restored_text,
            "restore": {
                "restored": r.restored,
                "unrestored": r.unrestored,
                "invented": r.invented,
                "ambiguous": r.ambiguous,
            },
        }

    @router.get("/review/audit")
    async def audit(c: CallerDep) -> list[dict[str, Any]]:
        need_restore(c)
        return [asdict(r) for r in review_audit[-200:]]

    return router
