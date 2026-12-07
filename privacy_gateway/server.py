"""The component as a small HTTP service, for systems that are not written in Python.

    pip install "privacy-gateway[ner,server]"
    PG_UPSTREAM_URL=https://llm.example/v1 PG_API_KEYS=<your key> privacy-gateway serve

It speaks the OpenAI chat-completions format, so an existing client changes one thing: its base URL.

    POST /v1/chat/completions   mask the request, check it, forward it to PG_UPSTREAM_URL, restore the reply
    POST /v1/redact             {"text"}                -> {"text", "request_id", "held", ...}
    POST /v1/restore            {"request_id", "text"}  -> {"text", "restored", "unrestored", ...}
    POST /v1/guard              {"text"}                -> 200, or 422 naming the ID types still visible
    GET  /health                no key needed; says whether the detector is ready, never any content

What /v1/chat/completions does with a request
    - every message's text, tool-call arguments and tool results are masked with one shared numbering;
    - images, audio and files cannot be checked and are refused (400), never passed through;
    - a held request (422, code "held") or one with an ID still visible (422, "egress_blocked") is not sent;
    - the upstream's reply text and tool-call arguments get the real values back;
    - "stream": true is accepted, but the reply arrives in one piece: a placeholder cut in half across two
      chunks could not be restored, so the reply is restored whole and then sent as a single event.

Settings (environment)
    PG_UPSTREAM_URL       base URL of the answering LLM, e.g. https://api.example/v1. Needed for chat only.
    PG_UPSTREAM_API_KEY   its key. Callers never see it.
    PG_UPSTREAM_MODEL     send this model name whatever the caller asked for (optional).
    PG_UPSTREAM_TIMEOUT   seconds, default 120.
    PG_API_KEYS           comma-separated keys callers must send as "Authorization: Bearer <key>".
    PG_NO_AUTH=true       run without caller keys. Refused unless set on purpose: /v1/restore returns real values.
    PG_DETECTOR           hybrid (default) or rules.          PG_CHECKER=true   the optional local checker LLM.
    PG_ALLOW_HELD=true    send held requests anyway (not recommended).
    PG_SYSTEM_MESSAGES    rules (default): "system" and "developer" messages are the developer's own instructions,
                          so only IDs are masked in them. full: run the name model on them too (use this if
                          customer text is put into the system prompt).
    VAULT_PATH, VAULT_KEY keep placeholder maps in an encrypted file; without them they live in memory.

Nothing here logs request or reply text.
"""

from __future__ import annotations

import hmac
import json
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from privacy_gateway import __version__
from privacy_gateway.engine import model as _model
from privacy_gateway.gateway import SYSTEM_ROLES, Conversation, EgressBlocked, Gateway, Held, UnknownRequest

MAX_BODY_BYTES = 2_000_000


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


@dataclass
class Settings:
    upstream_url: str | None = None
    upstream_api_key: str | None = None
    upstream_model: str | None = None
    upstream_timeout: float = 120.0
    api_keys: tuple[str, ...] = ()
    no_auth: bool = False
    detector: str = "hybrid"
    checker: bool = False
    allow_held: bool = False
    system_messages: str = "rules"
    extra_headers: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Settings:
        keys = tuple(k.strip() for k in os.environ.get("PG_API_KEYS", "").split(",") if k.strip())
        return cls(
            upstream_url=os.environ.get("PG_UPSTREAM_URL", "").strip().rstrip("/") or None,
            upstream_api_key=os.environ.get("PG_UPSTREAM_API_KEY", "").strip() or None,
            upstream_model=os.environ.get("PG_UPSTREAM_MODEL", "").strip() or None,
            upstream_timeout=float(os.environ.get("PG_UPSTREAM_TIMEOUT", "120")),
            api_keys=keys,
            no_auth=_flag("PG_NO_AUTH"),
            detector=os.environ.get("PG_DETECTOR", "hybrid").strip() or "hybrid",
            checker=_flag("PG_CHECKER"),
            allow_held=_flag("PG_ALLOW_HELD"),
            system_messages=os.environ.get("PG_SYSTEM_MESSAGES", "rules").strip() or "rules",
        )


class ConfigError(RuntimeError):
    """The service will not start with these settings."""


class _Refused(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def _error(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    body = {"error": {"message": message, "type": "privacy_gateway_error", "code": code, **extra}}
    return JSONResponse(body, status_code=status)


# ---------------------------------------------------------------- masking a chat request
def _mask_json_text(conv: Conversation, raw: str) -> str:
    """Tool-call arguments are JSON in a string: mask the string values, keep it valid JSON."""
    try:
        data = json.loads(raw)
    except ValueError:
        return conv.mask(raw)

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return conv.mask(v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    return json.dumps(walk(data), ensure_ascii=False)


def _mask_message(conv: Conversation, message: Any, system_messages: str = "rules") -> dict[str, Any]:
    if not isinstance(message, dict):
        raise _Refused(400, "bad_request", "each message must be an object")
    out = dict(message)
    own = system_messages == "rules" and message.get("role") in SYSTEM_ROLES
    content = message.get("content")
    if isinstance(content, str):
        out["content"] = conv.mask(content, rules_only=own)
    elif isinstance(content, list):
        parts = []
        for part in content:
            if not (isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)):
                raise _Refused(
                    400, "unsupported_content", "only text can be checked; images, audio and files are refused"
                )
            parts.append({**part, "text": conv.mask(part["text"], rules_only=own)})
        out["content"] = parts
    elif content is not None:
        raise _Refused(400, "bad_request", "message content must be text or a list of text parts")

    calls = message.get("tool_calls")
    if calls is not None:
        if not isinstance(calls, list):
            raise _Refused(400, "bad_request", "tool_calls must be a list")
        masked_calls = []
        for call in calls:
            fn = call.get("function") if isinstance(call, dict) else None
            if not isinstance(fn, dict) or not isinstance(fn.get("arguments", ""), str):
                raise _Refused(400, "bad_request", "each tool call needs function.arguments as a string")
            masked_calls.append(
                {**call, "function": {**fn, "arguments": _mask_json_text(conv, fn.get("arguments", ""))}}
            )
        out["tool_calls"] = masked_calls
    legacy = message.get("function_call")
    if isinstance(legacy, dict) and isinstance(legacy.get("arguments"), str):
        out["function_call"] = {**legacy, "arguments": _mask_json_text(conv, legacy["arguments"])}
    return out


# ---------------------------------------------------------------- restoring the reply
def _restore_json_text(gw: Gateway, request_id: str, raw: str) -> str:
    """Restore inside JSON string values, so a real value with a quote or a line break cannot break the JSON."""
    try:
        data = json.loads(raw)
    except ValueError:
        return gw.restore(request_id, raw).text

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return gw.restore(request_id, v).text
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    return json.dumps(walk(data), ensure_ascii=False)


def _restore_reply(gw: Gateway, request_id: str, reply: dict[str, Any]) -> dict[str, Any]:
    choices = reply.get("choices")
    if not isinstance(choices, list):
        raise _Refused(502, "upstream_error", "the LLM's reply was not in the chat-completions format")
    for choice in choices:
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise _Refused(502, "upstream_error", "the LLM's reply was not in the chat-completions format")
        if isinstance(message.get("content"), str):
            message["content"] = gw.restore(request_id, message["content"]).text
        for call in message.get("tool_calls") or []:
            fn = call.get("function") if isinstance(call, dict) else None
            if isinstance(fn, dict) and isinstance(fn.get("arguments"), str):
                fn["arguments"] = _restore_json_text(gw, request_id, fn["arguments"])
        legacy = message.get("function_call")
        if isinstance(legacy, dict) and isinstance(legacy.get("arguments"), str):
            legacy["arguments"] = _restore_json_text(gw, request_id, legacy["arguments"])
    return reply


def _as_stream(reply: dict[str, Any]) -> StreamingResponse:
    """The whole restored reply as one chat.completion.chunk, then [DONE]."""
    chunk = {k: v for k, v in reply.items() if k != "choices"}
    chunk["object"] = "chat.completion.chunk"
    chunk["choices"] = []
    for choice in reply["choices"]:
        message = dict(choice["message"])
        for i, call in enumerate(message.get("tool_calls") or []):
            call.setdefault("index", i)
        chunk["choices"].append(
            {"index": choice.get("index", 0), "delta": message, "finish_reason": choice.get("finish_reason")}
        )

    def events() -> Any:
        yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


# ---------------------------------------------------------------- the app
def create_app(
    settings: Settings | None = None, gateway: Gateway | None = None, upstream: httpx.Client | None = None
) -> FastAPI:
    cfg = settings or Settings.from_env()
    if not cfg.api_keys and not cfg.no_auth:
        raise ConfigError("set PG_API_KEYS (keys callers must send), or PG_NO_AUTH=true to run without them on purpose")
    if cfg.system_messages not in ("rules", "full"):
        raise ConfigError("PG_SYSTEM_MESSAGES must be rules or full")
    gw = gateway or Gateway(cfg.detector, checker=cfg.checker)
    client = upstream or httpx.Client(timeout=cfg.upstream_timeout)
    app = FastAPI(title="Privacy Gateway", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def _gate(request: Request, call_next: Any) -> Response:
        if request.url.path != "/health":
            if cfg.api_keys:
                scheme, _, sent = request.headers.get("authorization", "").partition(" ")
                ok = scheme.lower() == "bearer" and any(hmac.compare_digest(sent.strip(), k) for k in cfg.api_keys)
                if not ok:
                    return _error(401, "invalid_api_key", "missing or wrong gateway key")
            if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
                return _error(413, "too_large", "request body is too large")
        response: Response = await call_next(request)
        return response

    @app.exception_handler(_Refused)
    async def _refused(_: Request, e: _Refused) -> JSONResponse:
        return _error(e.status, e.code, e.message, **e.extra)

    @app.exception_handler(Held)
    async def _held(_: Request, e: Held) -> JSONResponse:
        return _error(
            422,
            "held",
            "not sent: the gateway is not sure every private detail is hidden, so a person should look",
            reasons=e.reasons,
            leftovers=e.leftovers,
            request_id=e.request_id,
        )

    @app.exception_handler(EgressBlocked)
    async def _blocked(_: Request, e: EgressBlocked) -> JSONResponse:
        return _error(422, "egress_blocked", "not sent: an ID is still visible after masking", types=e.types)

    async def _body(request: Request) -> dict[str, Any]:
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            raise _Refused(413, "too_large", "request body is too large")
        try:
            data = json.loads(raw)
        except ValueError:
            raise _Refused(400, "bad_request", "the body must be JSON") from None
        if not isinstance(data, dict):
            raise _Refused(400, "bad_request", "the body must be a JSON object")
        return data

    def _text(data: dict[str, Any], key: str = "text") -> str:
        value = data.get(key)
        if not isinstance(value, str) or not value:
            raise _Refused(400, "bad_request", f'"{key}" must be a non-empty string')
        return value

    @app.get("/health")
    def health() -> JSONResponse:
        ready = gw.detector == "rules" or _model.is_loaded()
        body = {
            "status": "ok" if ready else "loading",
            "version": __version__,
            "detector": gw.detector,
            "model_loaded": _model.is_loaded(),
            "upstream_configured": cfg.upstream_url is not None,
            "vault": "file" if getattr(gw.vault, "persistent", False) else "memory",
        }
        return JSONResponse(body, status_code=200 if ready else 503)

    @app.post("/v1/redact")
    async def redact(request: Request) -> JSONResponse:
        data = await _body(request)
        lang = data.get("lang")
        try:
            r = await _run(gw.redact, _text(data), lang=lang if isinstance(lang, str) else None)
        except ValueError:
            raise _Refused(400, "bad_request", "unknown lang") from None
        return JSONResponse(
            {
                "text": r.text,
                "request_id": r.request_id,
                "held": r.held,
                "hold_reasons": r.hold_reasons,
                "lang": r.lang,
                "spans": [
                    {"start": s.start, "end": s.end, "type": s.type.value, "placeholder": p, "source": s.source.value}
                    for s, p in zip(r.spans, r.placeholders, strict=True)
                ],
            }
        )

    @app.post("/v1/restore")
    async def restore(request: Request) -> JSONResponse:
        data = await _body(request)
        try:
            r = gw.restore(_text(data, "request_id"), _text(data))
        except UnknownRequest:
            raise _Refused(404, "unknown_request", "no placeholder map for this request id") from None
        return JSONResponse(
            {
                "text": r.text,
                "restored": r.restored,
                "unrestored": r.unrestored,
                "invented": r.invented,
                "ambiguous": r.ambiguous,
            }
        )

    @app.post("/v1/guard")
    async def guard(request: Request) -> JSONResponse:
        gw.guard(_text(await _body(request)))
        return JSONResponse({"ok": True})

    def _chat(data: dict[str, Any]) -> tuple[dict[str, Any], str, int]:
        messages = data.get("messages")
        if not isinstance(messages, list) or not messages:
            raise _Refused(400, "bad_request", '"messages" must be a non-empty list')
        conv = gw.conversation()
        outgoing = {k: v for k, v in data.items() if k not in ("messages", "stream", "stream_options")}
        outgoing["messages"] = [_mask_message(conv, m, cfg.system_messages) for m in messages]
        outgoing["stream"] = False
        if cfg.upstream_model:
            outgoing["model"] = cfg.upstream_model
        # everything else that carries text (tool definitions, response formats) is the developer's own,
        # but it still leaves the network, so the outgoing check reads it too
        rest = {k: v for k, v in outgoing.items() if k != "messages"}
        gw.guard(json.dumps(rest, ensure_ascii=False))
        request_id = conv.commit(allow_held=cfg.allow_held)

        headers = dict(cfg.extra_headers)
        if cfg.upstream_api_key:
            headers["Authorization"] = f"Bearer {cfg.upstream_api_key}"
        try:
            r = client.post(f"{cfg.upstream_url}/chat/completions", json=outgoing, headers=headers)
        except httpx.HTTPError as e:
            raise _Refused(502, "upstream_unreachable", f"the LLM could not be reached ({type(e).__name__})") from None
        if r.status_code != 200:
            raise _Refused(502, "upstream_error", f"the LLM answered HTTP {r.status_code}")
        try:
            reply = r.json()
        except ValueError:
            raise _Refused(502, "upstream_error", "the LLM's reply was not JSON") from None
        if not isinstance(reply, dict):
            raise _Refused(502, "upstream_error", "the LLM's reply was not in the chat-completions format")
        return _restore_reply(gw, request_id, reply), request_id, conv.count

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        if cfg.upstream_url is None:
            raise _Refused(503, "no_upstream", "PG_UPSTREAM_URL is not set, so there is no LLM to forward to")
        data = await _body(request)
        reply, request_id, masked = await _run(_chat, data)
        response: Response = _as_stream(reply) if data.get("stream") is True else JSONResponse(reply)
        response.headers["x-privacy-gateway-request-id"] = request_id
        response.headers["x-privacy-gateway-masked"] = str(masked)
        return response

    return app


async def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    """Detection and the upstream call block, so they run in a worker thread."""
    import asyncio

    return await asyncio.to_thread(fn, *args, **kwargs)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    cfg = Settings.from_env()
    if not cfg.api_keys and not cfg.no_auth:
        raise ConfigError("set PG_API_KEYS (keys callers must send), or PG_NO_AUTH=true to run without them on purpose")
    gw = Gateway(cfg.detector, checker=cfg.checker, preload=True)
    uvicorn.run(create_app(cfg, gw), host=host, port=port, server_header=False, log_level="info")
