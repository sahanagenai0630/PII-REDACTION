"""In-network privacy gateway: detect -> redact -> (external LLM) -> restore.

    uv run uvicorn app.main:app --port 8000      # then open http://localhost:8000

Endpoints
  POST /api/redact     {text, system, lang?}              -> spans, redacted_text, request_id
  POST /api/restore    {request_id, text}                 -> restored_text + restore report
  POST /api/roundtrip  {text, system, task, lang?, stub?} -> everything above + llm_reply
  GET  /api/health
  GET  /api/samples    demo letters (synthetic)
  GET  /api/results    latest evaluation tables (docs/results/*.json)
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from privacy_gateway.contracts.api import MAX_TEXT_CHARS
from privacy_gateway.engine import llm
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import detect, guess_lang
from privacy_gateway.engine.tokenise import redact, restore
from privacy_gateway.engine.vault import Vault

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"


def _load_env() -> None:
    """Minimal .env / .env.secrets loader (no extra dependency). Real env vars win."""
    for name in (".env", ".env.secrets"):
        p = ROOT / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.environ.get("PII_SKIP_WARMUP") != "1":
        model_det.get_model()  # load the local model once at startup
    yield


app = FastAPI(title="PII redaction gateway (POC)", version="1.0", lifespan=lifespan)
vault = Vault()


@app.middleware("http")
async def _no_cache(request: Request, call_next):
    # demo UI changes often: never let the browser run a stale page against a newer API
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


Lang = Literal["en", "hi", "hi-Latn", "de", "fr", "es"]
SystemT = Literal["A", "B", "C"]
TaskT = Literal["draft_reply", "summarise", "classify_intent"]


class RedactIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    system: SystemT = "C"
    lang: Lang | None = None


class RestoreIn(BaseModel):
    request_id: str
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


class RoundtripIn(RedactIn):
    task: TaskT = "draft_reply"
    # Normally omitted: the gateway picks the provider itself (LLM_PROVIDER, default auto = local first).
    provider: Literal["auto", "ollama", "llamacpp", "stub", "gemini"] | None = None
    stub: bool = False  # same as provider="stub" (tests)


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
    # never echo the input text back
    fields = sorted({".".join(str(p) for p in e["loc"][1:]) for e in exc.errors()})
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "invalid_request", "message": f"invalid fields: {', '.join(fields)}"}},
    )


def _redact(body: RedactIn) -> dict:
    lang = body.lang or guess_lang(body.text)
    spans, ms = detect(body.text, body.system, lang)
    red = redact(body.text, spans)
    request_id = vault.put(red.mapping)
    return {
        "request_id": request_id,
        "system": body.system,
        "lang": lang,
        "latency_ms": round(ms, 1),
        "redacted_text": red.redacted_text,
        "spans": [
            {
                "start": s.start,
                "end": s.end,
                "type": s.type.value,
                "text": s.text,  # shown in the in-network UI only; never sent to the LLM
                "source": s.source.value,
                "score": s.score,
                "validated": s.validated,
                "placeholder": tok,
            }
            for s, tok in zip(spans, red.span_tokens)
        ],
    }


@app.post("/api/redact")
def api_redact(body: RedactIn) -> dict:
    return _redact(body)


@app.post("/api/restore")
def api_restore(body: RestoreIn) -> dict:
    mapping = vault.get(body.request_id)
    if mapping is None:
        raise HTTPException(404, "unknown or expired request_id")
    r = restore(body.text, mapping)
    return {
        "restored_text": r.restored_text,
        "restored": r.restored,
        "unrestored": r.unrestored,
        "invented": r.invented,
    }


@app.post("/api/roundtrip")
def api_roundtrip(body: RoundtripIn) -> dict:
    red = _redact(body)
    try:
        reply, provider = llm.complete(body.task, red["redacted_text"], provider="stub" if body.stub else body.provider)
    except llm.EgressBlocked as e:
        return {**red, "blocked": True, "blocked_types": e.types, "llm_reply": None, "provider": None}
    except Exception as e:  # LLM/network failure: surface it, never retry with raw text
        return {
            **red,
            "blocked": False,
            "llm_error": f"{type(e).__name__}: {str(e)[:300]}",
            "llm_reply": None,
            "provider": None,
        }
    mapping = vault.get(red["request_id"]) or {}
    r = restore(reply, mapping)
    return {
        **red,
        "blocked": False,
        "provider": provider,
        "llm_reply": reply,
        "restored_text": r.restored_text,
        "restore": {"restored": r.restored, "unrestored": r.unrestored, "invented": r.invented},
    }


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "model": model_det.MODEL_ID,
        "model_loaded": model_det.is_loaded(),
        "llm": llm.describe(llm.choose_provider()),
        "vault_entries": len(vault),
    }


@app.get("/api/samples")
def samples() -> list[dict]:
    return json.loads((STATIC / "samples.json").read_text(encoding="utf-8"))


@app.get("/api/results")
def results() -> dict:
    out = {}
    for split in ("dev", "test"):
        p = ROOT / "docs" / "results" / f"{split}_results.json"
        if p.exists():
            out[split] = json.loads(p.read_text(encoding="utf-8"))
    return out


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")
