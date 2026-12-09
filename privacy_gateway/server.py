"""The component as a small HTTP service, for systems that are not written in Python.

    pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"
    PG_UPSTREAM_URL=https://llm.example/v1 PG_API_KEYS=<your key> privacy-gateway serve

It speaks the OpenAI chat-completions format, so an existing client changes one thing: its base URL.
The full reference is docs/component/http-api.md, with an OpenAPI description next to it.

    POST   /v1/chat/completions    mask the request, check it, forward it to PG_UPSTREAM_URL, restore the reply
    GET    /v1/models              the model the operator fixed, or the upstream's list reduced to ids
    POST   /v1/redact              {"text"}                -> {"text", "request_id", "held", ...}
    POST   /v1/restore             {"request_id", "text"}  -> {"text", "restored", "unrestored", ...}
    POST   /v1/guard               {"text"}                -> 200, or 422 naming the ID types still visible
    POST   /v1/forget              {"request_id"}          -> delete that placeholder map now
    DELETE /v1/requests/{id}       the same, for clients that prefer the verb
    GET    /health                 no key: only the status. With a key: detector, pack, vault, checker.
    /v1/embeddings, /v1/completions, /v1/responses           404 "unsupported_endpoint": nothing is passed through

What /v1/chat/completions does with a request
    - every message is masked with one shared numbering; a message field that cannot be masked or
      checked is refused (400), never passed through. The same goes for images, audio and files;
    - only a fixed list of top-level fields is forwarded (FORWARDED_FIELDS). `user`, `metadata`, `store`,
      `safety_identifier` and `prompt_cache_key` are dropped. Anything else is refused with 400
      "unsupported_parameter" unless the operator lists it in PG_FORWARD_FIELDS;
    - every string in `stop`, `tools`, `tool_choice` and `response_format` is masked like a system message:
      the rules, plus every value this request already hides in its messages. Function names go out as
      written and are refused if a private detail is found in them;
    - the complete outgoing body is then checked once more; an ID still visible stops the request
      (422 "egress_blocked", naming the field). A held request (422 "held") is not sent either;
    - the upstream's reply text, reasoning, refusal and tool-call arguments get the real values back;
    - the placeholder map is deleted as soon as the reply is restored, and on every failure
      (PG_KEEP_MAPS=true keeps it until it expires);
    - "stream": true is accepted, but the reply arrives in one piece: a placeholder cut in half across two
      chunks could not be restored, so the reply is restored whole and then sent as a single event.

Placeholder maps belong to the key that created them: another key gets 404 for the same request id.

Settings (environment). A wrong value stops the start and names the variable; it is never ignored.
    PG_UPSTREAM_URL            base URL of the answering LLM, e.g. https://api.example/v1 (http or https).
                               Needed for chat and for the upstream model list only.
    PG_UPSTREAM_API_KEY        its key. Callers never see it.   PG_UPSTREAM_API_KEY_FILE   read it from a file.
    PG_UPSTREAM_MODEL          send this model name whatever the caller asked for (optional).
    PG_UPSTREAM_TIMEOUT        seconds, default 120.
    PG_API_KEYS                comma-separated keys callers must send as "Authorization: Bearer <key>".
                               At least 16 characters each; a placeholder such as "replace-with-..." is refused.
    PG_API_KEYS_FILE           the same keys from a file, one per line (lines starting with # are ignored).
    PG_NO_AUTH=true            run without caller keys. Refused unless set on purpose: /v1/restore returns real values.
    PG_DETECTOR                hybrid (default) or rules.          PG_CHECKER=true   the optional local checker LLM.
    PG_SYSTEM_MESSAGES         rules (default): "system" and "developer" messages are the developer's own
                               instructions, so only IDs are masked in them. full: run the name model on them
                               too (use this if customer text is put into the system prompt).
    PG_HOLD_PROFILE            letters or chat: how cautious the hold logic is (default: the Gateway's own).
    PG_DEFAULT_LANG            en, hi, hi-Latn, de, fr or es: skip the language guess.
    PG_ALLOW_HELD              false (default), true (send held requests anyway, not recommended), or a
                               comma-separated list of hold reasons and leftover kinds that may be sent.
    PG_ALLOW_VALUES            comma-separated literal values that are never masked (your own support address).
    PG_FORWARD_FIELDS          extra top-level request fields to forward. Their strings are masked with the
                               rules only (no name model) and checked for IDs.
    PG_REMASK_KNOWN            true (default): a value masked in one message is masked in every other message
                               and forwarded field too. false: only where the detector finds it.
    PG_KEEP_MAPS=true          keep the placeholder map after a chat call, for a later /v1/restore.
    PG_MAX_BODY_BYTES          largest request body, default 2000000.
    PG_MAX_TEXT_CHARS          most characters of text to mask in one request, default 50000. With the name
                               model a separately masked text counts as at least 200 characters.
    PG_MAX_CONCURRENCY         requests masked at the same time, default 4. Others wait up to 10 seconds,
                               then get 429 "busy".
    PG_VAULT_PATH, PG_VAULT_KEY (or PG_VAULT_KEY_FILE)   keep placeholder maps in an encrypted file; without
                               them they live in memory. PG_VAULT_TTL_SECONDS: how long a kept map lives.
                               PG_VAULT_MAX_ENTRIES: the most maps kept at once. The older names without
                               the PG_ prefix still work (privacy_gateway/engine/vault.py).

Nothing here logs request or reply text, and no error message repeats it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from privacy_gateway import __version__
from privacy_gateway import config as _config
from privacy_gateway.config import ConfigError, GatewayConfig
from privacy_gateway.engine import model as _model
from privacy_gateway.engine.vault import VaultFull
from privacy_gateway.engine.tokenise import ANY_TOKEN_RE, BARE_RE, TOLERANT_RE
from privacy_gateway.gateway import Conversation, EgressBlocked, Gateway, Held, UnknownRequest
from privacy_gateway.messages import (
    ARGUMENT_SINGLES,
    UnsupportedMessage,
    check_identifier,
    guard_payload,
    mask_message,
    restore_json_text,
)

__all__ = ["ConfigError", "Settings", "create_app", "serve"]

log = logging.getLogger("privacy_gateway.server")

MAX_BODY_BYTES = 2_000_000
MAX_TEXT_CHARS = 50_000
MAX_CONCURRENCY = 4
QUEUE_SECONDS = 10.0
BUSY_RETRY_AFTER = 2  # seconds a caller is told to wait after 429 "busy"

MIN_KEY_CHARS = 16  # a caller key from the environment must be at least this long
# With the name model one detector run costs about as much as this many characters of plain text,
# however short the text is. So every separately masked text counts as at least this much.
MIN_TEXT_CHARS = 200

# Top-level chat fields that are forwarded. Numbers and switches are type-checked. The fields that
# can carry text (MASKED_FIELDS: a stop sequence, the developer's tool and format definitions) are
# masked with the rules and with the values the messages of this request already hide. Everything
# is then read by the outgoing check.
FORWARDED_FIELDS = frozenset(
    {
        "model",
        "temperature",
        "top_p",
        "n",
        "max_tokens",
        "max_completion_tokens",
        "stop",
        "seed",
        "tools",
        "tool_choice",
        "response_format",
        "presence_penalty",
        "frequency_penalty",
        "logprobs",
        "top_logprobs",
        "logit_bias",
        "parallel_tool_calls",
        "reasoning_effort",
    }
)
MASKED_FIELDS = ("stop", "tools", "tool_choice", "response_format")
# Fields that identify the end user or tag the request for the provider's own storage. The answer
# does not depend on them, so they are dropped without an error: the LLM provider never learns them.
DROPPED_FIELDS = frozenset({"user", "metadata", "store", "safety_identifier", "prompt_cache_key"})
# Handled by the gateway itself, never forwarded as sent.
_OWN_FIELDS = frozenset({"messages", "stream", "stream_options"})
UNSUPPORTED_ENDPOINTS = ("/v1/embeddings", "/v1/completions", "/v1/responses")

_SAFE_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
# A model id: letters, digits and the punctuation providers use ("org/model-v1.5:free", "ft:base:org::id").
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+=-]{0,255}")
_TOKEN_ID = re.compile(r"[0-9]{1,12}")
# Values that are plainly a template's stand-in for a secret, not a secret.
_PLACEHOLDER_SECRET = re.compile(
    r"replace[-_ ]?(?:with|me)|change[-_ ]?(?:me|this)|your[-_ ]?(?:api[-_ ]?)?key|^<.*>$|^x{4,}$", re.I
)
_LONE_SURROGATE_ESCAPE = re.compile(rb"\\u[dD][89a-fA-F]")
_SECURITY_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_HELD_HINT = (
    "Nothing was sent. Rewrite or remove the detail named in reasons and leftovers and send again, "
    "or have a person review the text. The operator can allow chosen reasons with PG_ALLOW_HELD."
)


def _parse_allow_held(raw: str | None) -> bool | tuple[str, ...]:
    """PG_ALLOW_HELD: true, false, or the hold reasons and leftover kinds that may be sent."""
    if raw is None:
        return False
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    if len(names) == 1 and names[0].lower() in ("true", "false", "1", "0", "yes", "no"):
        return _config.parse_bool("PG_ALLOW_HELD", names[0])
    if not names or not all(_SAFE_NAME.fullmatch(n) for n in names):
        raise ConfigError(
            "PG_ALLOW_HELD must be true, false, or a comma-separated list of hold reasons and leftover kinds"
        )
    return names


@dataclass
class Settings:
    upstream_url: str | None = None
    upstream_api_key: str | None = field(default=None, repr=False)
    upstream_model: str | None = None
    upstream_timeout: float = 120.0
    api_keys: tuple[str, ...] = field(default=(), repr=False)
    no_auth: bool = False
    detector: str = "hybrid"
    checker: bool = False
    allow_held: bool | tuple[str, ...] = False
    system_messages: str = "rules"
    extra_headers: dict[str, str] = field(default_factory=dict)
    keep_maps: bool = False
    forward_fields: tuple[str, ...] = ()
    max_body_bytes: int = MAX_BODY_BYTES
    max_text_chars: int = MAX_TEXT_CHARS
    max_concurrency: int = MAX_CONCURRENCY
    queue_seconds: float = QUEUE_SECONDS
    hold_profile: str | None = None
    default_lang: str | None = None
    allow_values: tuple[str, ...] = ()
    remask_known: bool = True

    @classmethod
    def from_env(cls) -> Settings:
        """Read and check every setting. Raises ConfigError naming the first variable that is wrong."""
        gateway = GatewayConfig.from_env()
        keys = list(_config.env_list("PG_API_KEYS"))
        for line in (_config.env_file("PG_API_KEYS_FILE") or "").splitlines():
            if not line.strip().startswith("#"):
                keys.extend(part.strip() for part in line.split(",") if part.strip())
        upstream_key = _config.env_str("PG_UPSTREAM_API_KEY")
        key_file = _config.env_file("PG_UPSTREAM_API_KEY_FILE")
        if key_file is not None:
            if upstream_key is not None:
                raise ConfigError("set PG_UPSTREAM_API_KEY or PG_UPSTREAM_API_KEY_FILE, not both")
            upstream_key = key_file.strip() or None
            if upstream_key is None:
                raise ConfigError("PG_UPSTREAM_API_KEY_FILE: the file is empty")
        system_messages = _config.env_choice("PG_SYSTEM_MESSAGES", ("rules", "full"), "rules")
        max_body = _config.env_int("PG_MAX_BODY_BYTES", MAX_BODY_BYTES)
        max_text = _config.env_int("PG_MAX_TEXT_CHARS", MAX_TEXT_CHARS)
        max_concurrency = _config.env_int("PG_MAX_CONCURRENCY", MAX_CONCURRENCY)
        assert system_messages and max_body and max_text and max_concurrency
        settings = cls(
            upstream_url=_config.env_url("PG_UPSTREAM_URL"),
            upstream_api_key=upstream_key,
            upstream_model=_config.env_str("PG_UPSTREAM_MODEL"),
            upstream_timeout=_config.env_number("PG_UPSTREAM_TIMEOUT", 120.0),
            api_keys=tuple(dict.fromkeys(keys)),
            no_auth=_config.env_bool("PG_NO_AUTH"),
            detector=gateway.detector,
            checker=gateway.checker,
            allow_held=_parse_allow_held(_config.env_str("PG_ALLOW_HELD")),
            system_messages=system_messages,
            keep_maps=_config.env_bool("PG_KEEP_MAPS"),
            forward_fields=_config.env_list("PG_FORWARD_FIELDS"),
            max_body_bytes=max_body,
            max_text_chars=max_text,
            max_concurrency=max_concurrency,
            hold_profile=gateway.hold_profile,
            default_lang=gateway.default_lang,
            allow_values=gateway.allow_values,
            remask_known=_config.env_bool("PG_REMASK_KNOWN", True),
        )
        settings.check()
        if any(len(k) < MIN_KEY_CHARS for k in settings.api_keys):
            # only for keys from the environment: a deployment must not run on a key that can be guessed
            raise ConfigError(
                f"PG_API_KEYS: every key must be at least {MIN_KEY_CHARS} characters; "
                "`privacy-gateway init --env-file <file>` writes a random one"
            )
        return settings

    def check(self) -> None:
        """The checks that also apply to settings built in code, not read from the environment."""
        if not self.api_keys and not self.no_auth:
            raise ConfigError(
                "set PG_API_KEYS (keys callers must send), or PG_NO_AUTH=true to run without them on purpose"
            )
        if any(_PLACEHOLDER_SECRET.search(k) for k in self.api_keys):
            raise ConfigError(
                "PG_API_KEYS still holds the placeholder from a template; set a long random key "
                "(`privacy-gateway init --env-file <file>` writes one)"
            )
        if self.upstream_api_key is not None and _PLACEHOLDER_SECRET.search(self.upstream_api_key):
            raise ConfigError("PG_UPSTREAM_API_KEY still holds the placeholder from a template; set the real key")
        if self.system_messages not in ("rules", "full"):
            raise ConfigError("PG_SYSTEM_MESSAGES must be rules or full")
        if self.upstream_url is not None and not self.upstream_url.startswith(("http://", "https://")):
            raise ConfigError("PG_UPSTREAM_URL must be an http:// or https:// URL")
        if not 0 < self.upstream_timeout < float("inf"):
            raise ConfigError("PG_UPSTREAM_TIMEOUT must be a positive number")
        for name, value in (
            ("PG_MAX_BODY_BYTES", self.max_body_bytes),
            ("PG_MAX_TEXT_CHARS", self.max_text_chars),
            ("PG_MAX_CONCURRENCY", self.max_concurrency),
        ):
            if value < 1:
                raise ConfigError(f"{name} must be a whole number of 1 or more")
        for name in self.forward_fields:
            if not _SAFE_NAME.fullmatch(name) or name in _OWN_FIELDS:
                raise ConfigError("PG_FORWARD_FIELDS must be a comma-separated list of request field names")

    def gateway_config(self) -> GatewayConfig:
        """The Gateway these settings ask for; the vault and the model pack come from the environment."""
        base = GatewayConfig.from_env()
        return replace(
            base,
            detector=self.detector,
            checker=self.checker,
            hold_profile=self.hold_profile,
            default_lang=self.default_lang,
            allow_values=self.allow_values,
        )


class _Refused(Exception):
    """A request the service answers with an error. The message is ours; it never quotes the request."""

    def __init__(
        self, status: int, code: str, message: str, *, headers: dict[str, str] | None = None, **extra: Any
    ) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra
        self.headers = headers or {}


class _HeldRequest(Exception):
    """A chat request that was held. `request_id` is empty unless a map was kept for this caller."""

    def __init__(self, reasons: list[str], leftovers: list[str], request_id: str) -> None:
        super().__init__("held")
        self.reasons, self.leftovers, self.request_id = reasons, leftovers, request_id


def _no_constant(name: str) -> Any:
    """NaN and Infinity are not JSON, and they cannot be written into the body sent to the LLM."""
    raise ValueError("not a JSON number")


def _error(
    status: int, code: str, message: str, *, headers: dict[str, str] | None = None, **extra: Any
) -> JSONResponse:
    body = {"error": {"message": message, "type": "privacy_gateway_error", "code": code, **extra}}
    return JSONResponse(body, status_code=status, headers={**_SECURITY_HEADERS, **(headers or {})})


def _key_digest(key: bytes) -> bytes:
    return hashlib.sha256(key).digest()


def _caller_id(key: str, secret: bytes) -> str:
    """Who owns a placeholder map: a short name derived from the key under a secret, never the key itself.

    The name is written to the log as part of the request id. A plain hash of the key would let anyone
    who reads the log test guesses of the key against it, so it is an HMAC under `secret`.
    """
    return hmac.new(secret, key.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _owner_secret(gw: Gateway) -> bytes:
    """The secret behind `_caller_id`: derived from the vault key for the file vault, else new per process.

    A file vault keeps maps across a restart, so the owner names must come out the same again. Maps
    in memory are gone with the process, and so may the names be.
    """
    derive = getattr(gw.vault, "owner_secret", None)
    secret = derive() if callable(derive) else None
    return secret if isinstance(secret, bytes) and len(secret) >= 16 else os.urandom(32)


# ---------------------------------------------------------------- checking a chat request before any work
def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _whole(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _switch(v: Any) -> bool:
    return isinstance(v, bool)


def _word(v: Any) -> bool:
    return isinstance(v, str) and re.fullmatch(r"[A-Za-z_]{1,32}", v) is not None


def _token_biases(v: Any) -> bool:
    """logit_bias: token ids (digit strings) mapped to numbers. A key is not a place for text."""
    return isinstance(v, dict) and all(
        isinstance(k, str) and _TOKEN_ID.fullmatch(k) and _number(x) for k, x in v.items()
    )


# What each forwarded field may hold. A field that is meant to be a number or an id cannot carry
# text this way; the fields that are text (MASKED_FIELDS) are masked in `_chat`.
_FIELD_SHAPES: dict[str, Callable[[Any], bool]] = {
    "model": lambda v: isinstance(v, str) and _MODEL_ID.fullmatch(v) is not None,
    "temperature": _number,
    "top_p": _number,
    "presence_penalty": _number,
    "frequency_penalty": _number,
    "n": _whole,
    "max_tokens": _whole,
    "max_completion_tokens": _whole,
    "seed": _whole,
    "top_logprobs": _whole,
    "logprobs": _switch,
    "parallel_tool_calls": _switch,
    "reasoning_effort": _word,
    "stop": lambda v: isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v)),
    "tools": lambda v: isinstance(v, list) and all(isinstance(x, dict) for x in v),
    "tool_choice": lambda v: _word(v) or isinstance(v, dict),
    "response_format": lambda v: isinstance(v, dict),
    "logit_bias": _token_biases,
}


def _forwardable(data: dict[str, Any], extra_fields: tuple[str, ...]) -> dict[str, Any]:
    """The top-level fields that may travel on, as sent. Raises for a field that may not."""
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key in _OWN_FIELDS:
            continue
        if key in extra_fields:  # the operator's own list wins, also over the dropped fields
            out[key] = value
        elif key in FORWARDED_FIELDS:
            if value is None:
                continue  # null means "the default", which is what leaving it out means too
            if not _FIELD_SHAPES[key](value):
                raise _Refused(400, "bad_request", "a request field has the wrong type", param=key)
            out[key] = value
        elif key not in DROPPED_FIELDS:
            # the name is only repeated when it looks like a field name, so text put there is not echoed
            named: dict[str, Any] = {"param": key} if _SAFE_NAME.fullmatch(key) else {}
            raise _Refused(
                400,
                "unsupported_parameter",
                "this request field is not forwarded; the operator can allow it with PG_FORWARD_FIELDS",
                **named,
            )
    return out


def _text_chars(value: Any) -> int:
    """Characters of text under `value`: every string and every key.

    Written as a loop, not a recursion, so a deeply nested body cannot exhaust the stack here.
    """
    total = 0
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            total += len(item)
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            for k, v in item.items():
                total += len(k) if isinstance(k, str) else 0
                stack.append(v)
    return total


def _argument_runs(arguments: Any) -> int:
    """Detector runs one tool call's arguments can cost: one for all its strings, plus the single looks."""
    if not isinstance(arguments, str) or not arguments:
        return 1
    try:
        data = json.loads(arguments)
    except (ValueError, RecursionError):
        return 1
    strings = 0
    stack: list[Any] = [data]
    while stack and strings <= ARGUMENT_SINGLES:
        item = stack.pop()
        if isinstance(item, str):
            strings += bool(item)
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            stack.extend(item.values())
    return 1 if strings <= 1 else 1 + min(strings, ARGUMENT_SINGLES)


def _message_chars(messages: list[Any], per_text: int) -> int:
    """What the messages count towards PG_MAX_TEXT_CHARS.

    Their characters, with every separately masked text counted as at least `per_text` characters
    for each detector run it can cost. Without that floor a request made of thousands of one-word
    messages would be within the limit and keep a worker busy for minutes.
    """
    total = 0
    for message in messages:
        if not isinstance(message, dict):
            continue  # refused later, by mask_message
        for key, value in message.items():
            if key in ("role", "tool_call_id"):
                continue
            if isinstance(value, str):
                total += max(len(value), per_text) if value else 0
            elif isinstance(value, list):  # text parts or tool calls
                for item in value:
                    fn = item.get("function") if isinstance(item, dict) else None
                    runs = _argument_runs(fn.get("arguments")) if isinstance(fn, dict) else 1
                    total += max(_text_chars(item), per_text * runs)
            elif isinstance(value, dict):  # the older function_call
                total += max(_text_chars(value), per_text * _argument_runs(value.get("arguments")))
    return total


def _walk_definition(value: Any, leaf: Callable[[str], str], name: Callable[[str], str], named: bool) -> Any:
    """A copy of a forwarded field with `leaf` applied to every string and key, in a fixed order.

    `named` says that a string stored under "name" here is an identifier (a function or schema name):
    it gets `name` instead, because it must go out exactly as written.
    """
    if isinstance(value, str):
        return leaf(value) if value else value
    if isinstance(value, list):
        return [_walk_definition(x, leaf, name, named) for x in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, x in value.items():
            if named and k == "name" and isinstance(x, str):
                out[k] = name(x)
            else:
                inner = named and k in ("function", "json_schema", "custom")
                out[leaf(k) if k else k] = _walk_definition(x, leaf, name, inner)
        if len(out) != len(value):
            raise _Refused(400, "unsupported_content", "two keys of a request field are the same after masking")
        return out
    return value


def _mask_definitions(conv: Conversation, fields: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    """Mask the text of the forwarded fields named in `keys`; returns the new values by field name.

    These are the developer's own words (a stop sequence, tool and format definitions), like a
    system message: the rules run on every string and key, and every value the messages of this
    request already hide is hidden here too. The name model is not run; it would rewrite schema
    words. All strings are read in one detector run. A function or schema name goes out as written,
    so it is checked and refused if a private detail is found in it.
    """
    present = [k for k in keys if k in fields]
    strings: list[str] = []

    def collect(text: str) -> str:
        strings.append(text)
        return text

    for key in present:
        _walk_definition(fields[key], collect, lambda text: text, key != "stop")
    if not strings:
        return {}
    masked = iter(conv.mask_many(strings, rules_only=True))
    out: dict[str, Any] = {}
    for key in present:
        try:
            out[key] = _walk_definition(
                fields[key],
                lambda _: next(masked),
                lambda text: check_identifier(conv, text, f"{key}: name"),
                key != "stop",
            )
        except UnsupportedMessage as e:
            raise _Refused(400, e.code, str(e), param=key) from None
    return out


# ---------------------------------------------------------------- restoring the reply
def _bad_reply() -> _Refused:
    return _Refused(502, "upstream_error", "the LLM's reply was not in the chat-completions format")


def _leftover_placeholders(text: str) -> set[str]:
    """Placeholder-shaped text still present after restoring: invented, ambiguous or half-written."""
    found = {m.group(0) for m in TOLERANT_RE.finditer(text)}
    found.update(m.group(0) for m in ANY_TOKEN_RE.finditer(text))
    found.update(m.group(0) for m in BARE_RE.finditer(text))
    return found


def _restore_reply(gw: Gateway, request_id: str, reply: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Put the real values back into every text field of the reply, in place.

    The reply comes from another system, so every shape is checked before it is used: a reply that is
    not chat-completions shaped becomes 502, never a crash. Returns the reply and how many distinct
    placeholders could not be restored.
    """
    left: set[str] = set()

    def text(value: str) -> str:
        r = gw.restore(request_id, value)
        left.update(r.invented, r.ambiguous, r.leftover)
        return r.text

    def arguments(value: str) -> str:
        out = restore_json_text(gw, request_id, value)
        left.update(_leftover_placeholders(out))
        return out

    choices = reply.get("choices")
    if not isinstance(choices, list):
        raise _bad_reply()
    for choice in choices:
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise _bad_reply()
        content = message.get("content")
        if isinstance(content, str):
            message["content"] = text(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    raise _bad_reply()
                if isinstance(part.get("text"), str):
                    part["text"] = text(part["text"])
        elif content is not None:
            raise _bad_reply()
        for key in ("reasoning_content", "reasoning", "refusal"):
            if isinstance(message.get(key), str):
                message[key] = text(message[key])
        calls = message.get("tool_calls")
        if calls is not None:
            if not isinstance(calls, list):
                raise _bad_reply()
            for call in calls:
                fn = call.get("function") if isinstance(call, dict) else None
                if not isinstance(fn, dict):
                    raise _bad_reply()
                if isinstance(fn.get("arguments"), str):
                    fn["arguments"] = arguments(fn["arguments"])
                elif fn.get("arguments") is not None:
                    raise _bad_reply()
        legacy = message.get("function_call")
        if legacy is not None:
            if not isinstance(legacy, dict):
                raise _bad_reply()
            if isinstance(legacy.get("arguments"), str):
                legacy["arguments"] = arguments(legacy["arguments"])
            elif legacy.get("arguments") is not None:
                raise _bad_reply()
    return reply, len(left)


def _as_stream(reply: dict[str, Any]) -> StreamingResponse:
    """The whole restored reply as one chat.completion.chunk, then [DONE]. `_restore_reply` checked its shape."""
    chunk = {k: v for k, v in reply.items() if k != "choices"}
    chunk["object"] = "chat.completion.chunk"
    chunk["choices"] = []
    for choice in reply["choices"]:
        delta = dict(choice["message"])
        if isinstance(delta.get("content"), list):  # a stream delta carries plain text
            delta["content"] = "".join(p["text"] for p in delta["content"] if isinstance(p.get("text"), str))
        for i, call in enumerate(delta.get("tool_calls") or []):
            call.setdefault("index", i)
        chunk["choices"].append(
            {"index": choice.get("index", 0), "delta": delta, "finish_reason": choice.get("finish_reason")}
        )

    def events() -> Any:
        yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


def _retry_after(response: httpx.Response) -> dict[str, str]:
    """The upstream's Retry-After, passed on only when it is a plain number of seconds up to one day."""
    value = response.headers.get("retry-after", "").strip()
    if value.isascii() and value.isdigit() and len(value) <= 5 and int(value) <= 86_400:
        return {"Retry-After": str(int(value))}
    return {}


def _upstream_failure(response: httpx.Response) -> _Refused:
    """Our own words for an upstream error. The upstream's body is never passed on: it can quote the prompt."""
    status = response.status_code
    if status == 429:
        return _Refused(
            429,
            "upstream_rate_limited",
            "the LLM is rate limiting requests",
            headers=_retry_after(response),
            upstream_status=status,
        )
    if status == 503:
        return _Refused(
            503,
            "upstream_unavailable",
            "the LLM is temporarily unavailable",
            headers=_retry_after(response),
            upstream_status=status,
        )
    return _Refused(502, "upstream_error", f"the LLM answered HTTP {status}", upstream_status=status)


# ---------------------------------------------------------------- the app
def _build_gateway(cfg: Settings, *, preload: bool = False) -> Gateway:
    return cfg.gateway_config().create(preload=preload)


def create_app(
    settings: Settings | None = None, gateway: Gateway | None = None, upstream: httpx.Client | None = None
) -> FastAPI:
    cfg = settings or Settings.from_env()
    cfg.check()
    gw = gateway or _build_gateway(cfg)
    client = upstream or httpx.Client(timeout=cfg.upstream_timeout)
    app = FastAPI(title="Privacy Gateway", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    exposed = _config.plaintext_public_host(cfg.upstream_url)
    if exposed:
        log.warning(
            "PG_UPSTREAM_URL uses http:// to %s, which is not a loopback or private address: "
            "masked text and the upstream key will travel unencrypted",
            exposed,
        )

    # Keys are compared as SHA-256 digests: equal length whatever was sent, and bytes, so a key with
    # non-ASCII characters is simply wrong (401), not a crash.
    owner_secret = _owner_secret(gw)
    callers = {_key_digest(k.encode("utf-8")): _caller_id(k, owner_secret) for k in cfg.api_keys}

    def _caller(request: Request) -> str | None:
        """The id of the key this request carries; "anon" without keys; None for a missing or wrong key."""
        if not callers:
            return "anon"
        scheme, _, sent = request.headers.get("authorization", "").partition(" ")
        digest = _key_digest(sent.strip().encode("latin-1", "replace"))  # header text is latin-1 decoded bytes
        found = None
        for stored, caller in callers.items():  # no early exit: the time does not depend on which key matched
            if hmac.compare_digest(digest, stored):
                found = caller
        return found if scheme.lower() == "bearer" else None

    # Detection and the upstream call block, so they run in worker threads. The semaphore bounds how
    # many run at once; it is a threading one because it must hold until the thread has really ended,
    # also when the client has gone away.
    slots = threading.BoundedSemaphore(cfg.max_concurrency)
    workers = ThreadPoolExecutor(max_workers=cfg.max_concurrency, thread_name_prefix="privacy-gateway")

    async def _run(fn: Callable[..., Any], *args: Any) -> Any:
        deadline = time.monotonic() + cfg.queue_seconds
        while not slots.acquire(blocking=False):
            if time.monotonic() >= deadline:
                raise _Refused(
                    429,
                    "busy",
                    "the gateway is busy; try again shortly",
                    headers={"Retry-After": str(BUSY_RETRY_AFTER)},
                )
            await asyncio.sleep(0.02)
        once = threading.Lock()

        def release() -> None:
            if once.acquire(blocking=False):
                slots.release()

        def work() -> Any:
            try:
                return fn(*args)
            finally:
                release()

        try:
            future = workers.submit(work)
        except BaseException:
            release()
            raise
        try:
            return await asyncio.wrap_future(future)
        except asyncio.CancelledError:
            if future.cancel():  # the work never started, so it will never release the slot itself
                release()
            raise

    @app.middleware("http")
    async def _gate(request: Request, call_next: Any) -> Response:
        caller = _caller(request)
        request.state.caller = caller
        if request.url.path != "/health":
            if caller is None:
                return _error(
                    401, "invalid_api_key", "missing or wrong gateway key", headers={"WWW-Authenticate": "Bearer"}
                )
            length = request.headers.get("content-length")
            if length is not None:
                if not (length.isascii() and length.isdigit()):
                    return _error(400, "bad_request", "Content-Length must be a number")
                if len(length) > 12 or int(length) > cfg.max_body_bytes:
                    return _too_large_body()
        try:
            response: Response = await call_next(request)
        except Exception as e:
            # Only the kind of error and where it was raised: the message of an exception can quote
            # what it was working on, so it is not logged and not returned.
            tb = e.__traceback__
            while tb is not None and tb.tb_next is not None:
                tb = tb.tb_next
            where = f"{tb.tb_frame.f_code.co_filename}:{tb.tb_lineno}" if tb is not None else "unknown"
            log.error("unexpected %s at %s", type(e).__name__, where)
            return _error(500, "internal_error", "the gateway hit an unexpected error")
        for name, value in _SECURITY_HEADERS.items():
            response.headers[name] = value
        return response

    def _too_large_body() -> JSONResponse:
        return _error(413, "too_large", "request body is too large", limit=cfg.max_body_bytes, unit="bytes")

    @app.exception_handler(_Refused)
    async def _refused(_: Request, e: _Refused) -> JSONResponse:
        return _error(e.status, e.code, e.message, headers=e.headers, **e.extra)

    @app.exception_handler(Held)
    async def _held(_: Request, e: Held) -> JSONResponse:
        # raised outside the chat path: whatever id it carries is not one this caller could use
        return _held_error(e.reasons, e.leftovers, "")

    @app.exception_handler(_HeldRequest)
    async def _held_request(_: Request, e: _HeldRequest) -> JSONResponse:
        return _held_error(e.reasons, e.leftovers, e.request_id)

    @app.exception_handler(EgressBlocked)
    async def _blocked(_: Request, e: EgressBlocked) -> JSONResponse:
        return _error(422, "egress_blocked", "not sent: an ID is still visible after masking", types=e.types)

    @app.exception_handler(VaultFull)
    async def _vault_full(_: Request, e: VaultFull) -> JSONResponse:
        return _error(
            503,
            "vault_full",
            "too many placeholder maps are being kept; forget some or try again later",
            headers={"Retry-After": str(BUSY_RETRY_AFTER)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, e: StarletteHTTPException) -> JSONResponse:
        if e.status_code == 404:
            return _error(404, "not_found", "no such endpoint")
        if e.status_code == 405:
            allow = (e.headers or {}).get("Allow") or (e.headers or {}).get("allow")
            return _error(
                405,
                "method_not_allowed",
                "this endpoint does not accept that method",
                headers={"Allow": allow} if allow else None,
            )
        return _error(e.status_code, "http_error", "the request could not be handled")

    def _held_error(reasons: list[str], leftovers: list[str], request_id: str) -> JSONResponse:
        extra: dict[str, Any] = {"reasons": reasons, "leftovers": leftovers, "hint": _HELD_HINT}
        if request_id:  # only when a map was kept that this caller can still use
            extra["request_id"] = request_id
        return _error(
            422,
            "held",
            "not sent: the gateway is not sure every private detail is hidden, so a person should look",
            **extra,
        )

    async def _body(request: Request) -> dict[str, Any]:
        # Read piece by piece and stop at the limit: a body sent without Content-Length is not
        # buffered whole before it is refused.
        raw = bytearray()
        async for piece in request.stream():
            raw += piece
            if len(raw) > cfg.max_body_bytes:
                raise _Refused(413, "too_large", "request body is too large", limit=cfg.max_body_bytes, unit="bytes")
        try:
            data = json.loads(bytes(raw), parse_constant=_no_constant)
            if _LONE_SURROGATE_ESCAPE.search(raw):
                # "\\ud800" on its own parses, but the text cannot be written as UTF-8 again: not
                # into the vault, not to the LLM and not into the reply
                json.dumps(data, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            raise _Refused(400, "bad_request", "the body holds text that is not valid Unicode") from None
        except ValueError:
            raise _Refused(400, "bad_request", "the body must be JSON") from None
        except RecursionError:
            raise _Refused(400, "bad_request", "the body is nested too deeply") from None
        if not isinstance(data, dict):
            raise _Refused(400, "bad_request", "the body must be a JSON object")
        return data

    def _text(data: dict[str, Any], key: str = "text") -> str:
        value = data.get(key)
        if not isinstance(value, str) or not value:
            raise _Refused(400, "bad_request", f'"{key}" must be a non-empty string')
        return value

    def _limit_text(chars: int, what: str = "the text to mask is too long") -> None:
        """Refuse before any detection runs: the cost of a request is set by how much text it carries."""
        if chars > cfg.max_text_chars:
            raise _Refused(413, "too_large", what, limit=cfg.max_text_chars, unit="characters")

    # With the name model a text costs a detector run however short it is; the rules cost per character.
    per_text = MIN_TEXT_CHARS if gw.detector == "hybrid" else 0

    # ------------------------------------------------------------ placeholder maps belong to a caller
    def _internal(caller: str, request_id: str) -> str:
        """The vault id of a caller's map. Another caller's id never resolves to it."""
        return f"{caller}.{request_id}"

    def _adopt(caller: str, request_id: str) -> str:
        """Move a map the Gateway stored under its own id to this caller's name; returns the vault id."""
        mapping = gw.vault.get(request_id)
        if mapping is None:
            raise RuntimeError("the placeholder map that was just stored is missing")
        internal = _internal(caller, request_id)
        gw.vault.delete(request_id)  # first, so the move never needs room for two maps
        gw.vault.put(mapping, internal)
        return internal

    def _forget(caller: str, request_id: str) -> None:
        internal = _internal(caller, request_id)
        if gw.vault.get(internal) is None:
            raise _Refused(404, "unknown_request", "no placeholder map for this request id")
        gw.forget(internal)

    # ------------------------------------------------------------ health and models
    def _checker_state() -> Any:
        if not (cfg.checker or getattr(gw, "system", "") == "D"):
            return "off"
        try:
            from privacy_gateway.engine import escalate

            status = getattr(escalate, "checker_status", None)
            value = status() if callable(status) else "on"
        except Exception:
            return "unknown"
        return value if isinstance(value, (str, dict)) else "on"

    def _pack_id() -> str | None:
        if gw.detector != "hybrid":
            return None
        try:
            folder = _model.resolve_backend()[1]
        except Exception:
            return None
        return str(folder).rstrip("/").rsplit("/", 1)[-1] if folder else None

    @app.get("/health")
    def health(request: Request) -> JSONResponse:
        ready = gw.detector == "rules" or _model.is_loaded()
        body: dict[str, Any] = {"status": "ok" if ready else "loading"}
        if request.state.caller is not None:
            # how the service is set up is for its operators and callers, not for anyone who can reach the port
            body.update(
                version=__version__,
                detector=gw.detector,
                model_loaded=_model.is_loaded(),
                pack=_pack_id(),
                vault="file" if getattr(gw.vault, "persistent", False) else "memory",
                hold_profile=getattr(gw, "hold_profile", None) or cfg.hold_profile or "letters",
                upstream_configured=cfg.upstream_url is not None,
                checker=_checker_state(),
            )
        return JSONResponse(body, status_code=200 if ready else 503)

    def _upstream_headers() -> dict[str, str]:
        headers = dict(cfg.extra_headers)
        if cfg.upstream_api_key:
            headers["Authorization"] = f"Bearer {cfg.upstream_api_key}"
        return headers

    def _no_upstream() -> _Refused:
        return _Refused(503, "no_upstream", "PG_UPSTREAM_URL is not set, so there is no LLM to forward to")

    def _unreachable(e: Exception) -> _Refused:
        return _Refused(502, "upstream_unreachable", f"the LLM could not be reached ({type(e).__name__})")

    def _upstream_models() -> list[str]:
        try:
            r = client.get(f"{cfg.upstream_url}/models", headers=_upstream_headers())
        except httpx.HTTPError as e:
            raise _unreachable(e) from None
        if r.status_code != 200:
            raise _upstream_failure(r)
        try:
            listed = r.json()
        except ValueError:
            raise _Refused(502, "upstream_error", "the LLM's model list was not JSON") from None
        entries = listed.get("data") if isinstance(listed, dict) else None
        if not isinstance(entries, list):
            raise _Refused(502, "upstream_error", "the LLM's model list was not in the expected format")
        ids = [m.get("id") for m in entries if isinstance(m, dict)]
        return [i for i in ids if isinstance(i, str) and 0 < len(i) <= 256]

    @app.get("/v1/models")
    async def models() -> JSONResponse:
        if cfg.upstream_model:
            ids = [cfg.upstream_model]
        elif cfg.upstream_url is None:
            raise _no_upstream()
        else:
            ids = await asyncio.to_thread(_upstream_models)
        data = [{"id": i, "object": "model", "created": 0, "owned_by": "upstream"} for i in ids]
        return JSONResponse({"object": "list", "data": data})

    async def unsupported_endpoint() -> JSONResponse:
        raise _Refused(
            404,
            "unsupported_endpoint",
            "this service only implements /v1/chat/completions and /v1/models of the OpenAI API; "
            "nothing is passed through unmasked",
        )

    for path in UNSUPPORTED_ENDPOINTS:
        app.add_api_route(path, unsupported_endpoint, methods=["GET", "POST"])

    # ------------------------------------------------------------ the three steps, one at a time
    def _redact(text: str, lang: str | None, caller: str) -> dict[str, Any]:
        prefix = _internal(caller, "")
        r = gw.redact(text, lang=lang, request_id=prefix + str(uuid.uuid4()))
        return {
            "text": r.text,
            "request_id": r.request_id.removeprefix(prefix),
            "held": r.held,
            "hold_reasons": r.hold_reasons,
            "leftovers": r.leftovers,
            "lang": r.lang,
            "spans": [
                {"start": s.start, "end": s.end, "type": s.type.value, "placeholder": p, "source": s.source.value}
                for s, p in zip(r.spans, r.placeholders, strict=True)
            ],
        }

    @app.post("/v1/redact")
    async def redact(request: Request) -> JSONResponse:
        data = await _body(request)
        text = _text(data)
        lang = data.get("lang")
        if lang is not None and lang not in _config.LANGS:
            raise _Refused(400, "bad_request", '"lang" must be one of: ' + ", ".join(_config.LANGS))
        _limit_text(len(text))
        return JSONResponse(await _run(_redact, text, lang, request.state.caller))

    @app.post("/v1/restore")
    async def restore(request: Request) -> JSONResponse:
        data = await _body(request)
        request_id, text = _text(data, "request_id"), _text(data)
        _limit_text(len(text), "the text to restore is too long")
        try:
            # in a worker thread and inside the concurrency limit, like every other step: a long
            # text must not stop the event loop, which also answers /health
            r = await _run(gw.restore, _internal(request.state.caller, request_id), text)
        except UnknownRequest:
            raise _Refused(404, "unknown_request", "no placeholder map for this request id") from None
        return JSONResponse(
            {
                "text": r.text,
                "restored": r.restored,
                "unrestored": r.unrestored,
                "invented": r.invented,
                "ambiguous": r.ambiguous,
                "leftover": r.leftover,
                "complete": r.complete,
            }
        )

    @app.post("/v1/guard")
    async def guard(request: Request) -> JSONResponse:
        text = _text(await _body(request))
        _limit_text(len(text))
        await _run(gw.guard, text)
        return JSONResponse({"ok": True})

    @app.post("/v1/forget")
    async def forget(request: Request) -> JSONResponse:
        await _run(_forget, request.state.caller, _text(await _body(request), "request_id"))
        return JSONResponse({"forgotten": True})

    @app.delete("/v1/requests/{request_id}")
    async def forget_by_path(request: Request) -> JSONResponse:
        await _run(_forget, request.state.caller, str(request.path_params["request_id"]))
        return JSONResponse({"forgotten": True})

    # ------------------------------------------------------------ chat
    # the forwarded fields whose text is masked: the built-in ones and whatever the operator added
    text_fields = MASKED_FIELDS + tuple(k for k in cfg.forward_fields if k not in MASKED_FIELDS and k != "model")

    def _call_upstream(outgoing: dict[str, Any]) -> dict[str, Any]:
        try:
            r = client.post(f"{cfg.upstream_url}/chat/completions", json=outgoing, headers=_upstream_headers())
        except httpx.HTTPError as e:
            raise _unreachable(e) from None
        if r.status_code != 200:
            raise _upstream_failure(r)
        try:
            reply = r.json()
        except ValueError:
            raise _Refused(502, "upstream_error", "the LLM's reply was not JSON") from None
        if not isinstance(reply, dict):
            raise _bad_reply()
        return reply

    def _chat(messages: list[Any], fields: dict[str, Any], caller: str) -> tuple[dict[str, Any], str, int, int]:
        conv = gw.conversation(remask_known=cfg.remask_known)
        try:
            masked = [mask_message(conv, m, system_messages=cfg.system_messages) for m in messages]
        except UnsupportedMessage as e:
            raise _Refused(400, e.code, str(e)) from None
        outgoing = dict(fields)
        # after the messages, so a value they hide is hidden in a stop sequence or a tool definition too
        outgoing.update(_mask_definitions(conv, outgoing, text_fields))
        outgoing["messages"] = masked
        outgoing["stream"] = False
        if cfg.upstream_model:
            outgoing["model"] = cfg.upstream_model
        # The last check reads the whole body exactly as it will be sent, field by field so the
        # error can say where the ID is. Nothing is stored yet, so there is nothing to clean up.
        for key, value in outgoing.items():
            try:
                guard_payload(gw, {key: value})
            except EgressBlocked as e:
                raise _Refused(
                    422, "egress_blocked", "not sent: an ID is still visible after masking", types=e.types, field=key
                ) from None

        try:
            # a held request leaves no map behind, unless the operator keeps maps for a reviewer
            request_id = conv.commit(allow_held=cfg.allow_held, keep_held_map=cfg.keep_maps)
        except Held as e:
            if e.request_id:
                _adopt(caller, e.request_id)
            raise _HeldRequest(e.reasons, e.leftovers, e.request_id) from None
        except EgressBlocked as e:
            raise _Refused(
                422, "egress_blocked", "not sent: an ID is still visible after masking", types=e.types, field="messages"
            ) from None

        internal = _adopt(caller, request_id)
        try:
            reply, unrestored = _restore_reply(gw, internal, _call_upstream(outgoing))
        finally:
            # The map has done its job once the reply is restored, and it is of no use after a
            # failure. Keeping real values around for a day "in case" is the thing to avoid.
            if not cfg.keep_maps:
                gw.forget(internal)
        return reply, request_id, conv.count, unrestored

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        if cfg.upstream_url is None:
            raise _no_upstream()
        data = await _body(request)
        messages = data.get("messages")
        if not isinstance(messages, list) or not messages:
            raise _Refused(400, "bad_request", '"messages" must be a non-empty list')
        fields = _forwardable(data, cfg.forward_fields)
        chars = _text_chars(messages) + sum(_text_chars(fields[k]) for k in text_fields if k in fields)
        _limit_text(chars)  # the plain count first: nothing below reads a text longer than the limit
        _limit_text(
            chars - _text_chars(messages) + _message_chars(messages, per_text),
            "there is too much text to mask: with the name model each message, text part and tool call "
            f"counts as at least {MIN_TEXT_CHARS} characters",
        )
        try:
            reply, request_id, masked, unrestored = await _run(_chat, messages, fields, request.state.caller)
        except RecursionError:
            raise _Refused(400, "bad_request", "the body is nested too deeply") from None
        response: Response = _as_stream(reply) if data.get("stream") is True else JSONResponse(reply)
        response.headers["x-privacy-gateway-request-id"] = request_id
        response.headers["x-privacy-gateway-masked"] = str(masked)
        response.headers["x-privacy-gateway-unrestored"] = str(unrestored)
        return response

    return app


def _show_service_log() -> None:
    """Send the service's own warnings and errors to stderr when nothing else is listening.

    As a library the package stays silent unless the application sets up logging. Run as a service
    there is no application, so the start-up warning and the "unexpected error" lines would be lost.
    Neither ever holds request or reply text.
    """
    logger = logging.getLogger("privacy_gateway")
    listening = logging.root.handlers or [h for h in logger.handlers if not isinstance(h, logging.NullHandler)]
    if not listening:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        logger.addHandler(handler)
    if logger.level == logging.NOTSET:
        logger.setLevel(logging.INFO)


def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    ssl_certfile: str | None = None,
    ssl_keyfile: str | None = None,
) -> None:
    """Run the service. With `ssl_certfile` and `ssl_keyfile` it serves HTTPS itself."""
    import uvicorn

    cfg = Settings.from_env()
    if bool(ssl_certfile) != bool(ssl_keyfile):
        raise ConfigError("HTTPS needs both a certificate file and a key file")
    _show_service_log()
    gw = _build_gateway(cfg, preload=True)
    uvicorn.run(
        create_app(cfg, gw),
        host=host,
        port=port,
        server_header=False,
        log_level="info",
        ssl_certfile=ssl_certfile,
        ssl_keyfile=ssl_keyfile,
        # Connections beyond this are answered 503 by the server itself, before any request is read.
        # It is far above PG_MAX_CONCURRENCY because waiting requests hold a connection too.
        limit_concurrency=max(64, cfg.max_concurrency * 16),
        timeout_keep_alive=5,
    )
