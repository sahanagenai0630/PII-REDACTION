"""Gateway API (docs/project_brief.md section 6.3): /redact, /restore, /roundtrip, /health.

Run locally:

    DETECTOR_MODE=pipeline PROXY_MODE=pipeline python -m uvicorn api.app:app --port 8000   # real pipeline
    python -m uvicorn api.app:app --port 8000                                              # stub pipeline

`make demo` starts the real pipeline with the product UI (ui/dist) on http://localhost:8000.

Rules this file enforces:
- Errors are always {"error": {"code", "message"}} and never echo the input
  (FastAPI's default validation error echoes the request body, so it is replaced).
- /restore needs the restore role; every restore call that runs writes an audit row.
- /roundtrip returns the restored text only to the restore role.
- Logging goes through safe_log only.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from api.auth import Caller, KeyRing
from api.deps import ApiError, CallerDep
from api.ports import AuditPort, DetectorPort, ProxyPort, RestoreAuditRow, UnknownRequestError
from api.safe_log import safe_log
from api.stub import MemoryAudit, StubDetector, StubProxy
from privacy_gateway.contracts import (
    ComponentStatus,
    ErrorResponse,
    HealthResponse,
    RedactRequest,
    RedactResponse,
    RestoreRequest,
    RestoreResponse,
    RoundtripRequest,
    RoundtripResponse,
)


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse.model_validate({"error": {"code": code, "message": message}})
    return JSONResponse(status_code=status, content=body.model_dump())


def _validation_message(exc: RequestValidationError) -> str:
    """Field locations and error kinds only. Never pydantic's msg or input, which can hold the text."""
    parts = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ()) if x != "body") or "body"
        parts.append(f"{loc}: {err.get('type', 'invalid')}")
    return "; ".join(parts)


_RANK = {ComponentStatus.OK: 0, ComponentStatus.DEGRADED: 1, ComponentStatus.DOWN: 2}

_ERRORS: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 500)}


def create_app(
    detector: DetectorPort,
    proxy: ProxyPort,
    audit: AuditPort,
    keys: KeyRing,
) -> FastAPI:
    app = FastAPI(title="PII redaction gateway", version="0.1.0", responses=_ERRORS)
    app.state.keys = keys

    # ---- errors: one shape, never the input -------------------------------------------
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(422, "invalid_request", _validation_message(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 405: "method_not_allowed"}
        return _error(exc.status_code, codes.get(exc.status_code, "http_error"), "request not accepted")

    @app.exception_handler(Exception)
    async def _crash(_: Request, exc: Exception) -> JSONResponse:
        safe_log("unhandled_error", code=type(exc).__name__.lower())
        return _error(500, "internal_error", "internal error")

    # ---- timing log: route, status, ms; nothing from the body --------------------------
    @app.middleware("http")
    async def _timing(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        t0 = time.perf_counter()
        response = await call_next(request)
        safe_log(
            "http",
            route=request.url.path.strip("/") or "root",
            method=request.method.lower(),
            status=response.status_code,
            ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        return response

    async def _restore(c: Caller, request_id: Any, text: str) -> RestoreResponse:
        try:
            result = await detector.restore(request_id, text)
        except UnknownRequestError:
            raise ApiError(404, "unknown_request", "no placeholder map for this request id (or it expired)") from None
        await audit.restore(
            RestoreAuditRow(
                request_id=request_id,
                caller=c.name,
                role=c.role.value,
                n_restored=len(result.restored),
                n_unrestored=len(result.unrestored),
                n_invented=len(result.invented),
                n_ambiguous=len(result.ambiguous),
            )
        )
        safe_log(
            "restore",
            request_id=request_id,
            caller=c.name,
            n_restored=len(result.restored),
            n_invented=len(result.invented),
            n_ambiguous=len(result.ambiguous),
        )
        return result

    async def _complete(request_id: Any, redacted_text: str, task: Any) -> str:
        """Call the proxy; map its refusals to the one error shape. Never retries with other text."""
        from api.pipeline_adapter import EgressBlockedError, LlmUnavailableError
        from privacy_gateway.engine.llm import SyntheticOnlyRequired

        try:
            return await proxy.complete(request_id, redacted_text, task)
        except EgressBlockedError as e:
            safe_log("egress_blocked", request_id=request_id, entity_types=e.types)
            raise ApiError(409, "egress_blocked", "outgoing text still had " + ", ".join(e.types)) from None
        except SyntheticOnlyRequired:
            raise ApiError(503, "synthetic_only_required", "Gemini needs SYNTHETIC_ONLY=true") from None
        except LlmUnavailableError as e:
            safe_log("llm_unavailable", request_id=request_id, code=str(e).lower())
            raise ApiError(503, "llm_unavailable", "the LLM did not answer") from None

    async def _detect(req: RedactRequest) -> RedactResponse:
        from api.pipeline_adapter import SystemNotBuiltError

        try:
            return await detector.redact(req)
        except SystemNotBuiltError:
            raise ApiError(422, "system_not_built", f"system {req.system} is planned but not built") from None

    # ---- endpoints ----------------------------------------------------------------------
    @app.post("/redact", response_model=RedactResponse)
    async def redact(req: RedactRequest, c: CallerDep) -> RedactResponse:
        result = await _detect(req)
        safe_log(
            "redact",
            request_id=result.request_id,
            system=req.system,
            caller=c.name,
            n_spans=len(result.spans),
            entity_types=sorted({s.type for s in result.spans}),
            held=result.held,
        )
        return result

    @app.post("/restore", response_model=RestoreResponse)
    async def restore(req: RestoreRequest, c: CallerDep) -> RestoreResponse:
        if not c.can_restore:
            safe_log("restore_denied", request_id=req.request_id, caller=c.name, role=c.role)
            raise ApiError(403, "restore_role_required", "restoring real values needs the restore role")
        return await _restore(c, req.request_id, req.text)

    @app.post("/roundtrip", response_model=RoundtripResponse)
    async def roundtrip(req: RoundtripRequest, c: CallerDep) -> RoundtripResponse:
        red = await _detect(RedactRequest(text=req.text, system=req.system, lang_hint=req.lang_hint))
        if red.held:
            # fail closed: a held letter waits for human review and is not sent out automatically
            safe_log("roundtrip_held", request_id=red.request_id, hold_reasons=red.hold_reasons)
            raise ApiError(409, "held_for_review", "the letter is held for human review and was not sent to the LLM")
        reply = await _complete(red.request_id, red.redacted_text, req.task)
        out = RoundtripResponse(
            request_id=red.request_id,
            spans=red.spans,
            redacted_text=red.redacted_text,
            held=red.held,
            hold_reasons=red.hold_reasons,
            llm_reply=reply,
        )
        if c.can_restore:
            restored = await _restore(c, red.request_id, reply)
            out = out.model_copy(update={"restored_text": restored.restored_text, "restore": restored})
        safe_log("roundtrip", request_id=red.request_id, system=req.system, task=req.task, caller=c.name)
        return out

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        parts = await detector.health()
        parts["proxy"] = await proxy.health()
        overall = max(parts.values(), key=lambda s: _RANK[s])
        return HealthResponse(status=overall, **parts)

    return app


def _ensure_demo_keys() -> str:
    """DEMO_MODE: two generated keys (case officer = restore role, viewer = redact role), new each start."""
    import secrets

    officer, viewer = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    os.environ["DEMO_OFFICER_KEY"], os.environ["DEMO_VIEWER_KEY"] = officer, viewer
    return f"{officer}:demo-officer:restore,{viewer}:demo-viewer:redact"


def app_from_env() -> FastAPI:
    """Build the app from environment variables (DETECTOR_MODE / PROXY_MODE = stub | pipeline)."""
    pii_logger = logging.getLogger("pii")
    if not pii_logger.handlers:  # safe_log lines go to stderr as JSON, one per line
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        pii_logger.addHandler(handler)
        pii_logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))
    _load_env_files()
    detector_mode = os.environ.get("DETECTOR_MODE", "stub")
    proxy_mode = os.environ.get("PROXY_MODE", "stub")
    if detector_mode not in ("stub", "pipeline") or proxy_mode not in ("stub", "pipeline"):
        raise RuntimeError("DETECTOR_MODE and PROXY_MODE must be stub or pipeline")
    key_spec = os.environ.get("GATEWAY_API_KEYS", "")
    if os.environ.get("DEMO_MODE", "").lower() == "true":
        key_spec = ",".join(filter(None, [key_spec, _ensure_demo_keys()]))
    keys = KeyRing.parse(key_spec)
    if detector_mode == "stub" and proxy_mode == "stub":
        return create_app(detector=StubDetector(), proxy=StubProxy(), audit=MemoryAudit(), keys=keys)

    from api.pipeline_adapter import PipelineDetector, PipelineProxy
    from api.product import build_router

    detector = PipelineDetector()
    proxy = PipelineProxy()
    app = create_app(detector=detector, proxy=proxy, audit=MemoryAudit(), keys=keys)
    app.include_router(build_router(detector, proxy))
    from api.mvp_router import build_mvp_router

    app.include_router(build_mvp_router(detector.vault, proxy.describe))  # MVP (/v2): the POC routes are unchanged
    if os.environ.get("PII_SKIP_WARMUP") != "1":
        from privacy_gateway.engine import model as model_det

        model_det.get_model()  # load the NER model once, before the first request
    ui = Path(__file__).resolve().parent.parent / "ui" / "dist"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")
    return app


def _load_env_files() -> None:
    """.env then .env.secrets, without overriding real environment variables. Values are never logged."""
    root = Path(__file__).resolve().parent.parent
    for name in (".env", ".env.secrets"):
        p = root / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


app = app_from_env()
