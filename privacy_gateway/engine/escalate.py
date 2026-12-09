"""System D: hybrid (C) plus a local LLM double-check on the uncertain band (project brief, escalation).

Model spans with LOW <= score < HIGH go to a local model through Ollama (Qwen3.5 by default), with about 200
characters of context either side, thinking off, and a fixed JSON schema:

    {"is_pii": bool, "type": "<ENTITY>"}

Outcomes, all fail closed (hard rule 5):
- valid JSON, is_pii true          -> kept masked; source becomes "llm" (the LLM confirmed it)
- valid JSON, is_pii false         -> unmasked (the only way D differs from C: fewer false masks)
- timeout, invalid JSON, unknown type, Ollama down -> kept masked, source stays "model"

Spans outside the band are left exactly as C has them.

The checker is sent ORIGINAL text (the candidate and its context), so it must be an endpoint inside
your own network. That is enforced, not assumed: before any call the endpoint's host is checked and
anything that is not plainly local is refused (see `endpoint_is_local`). A refused endpoint behaves
like a checker that is down: the detail stays masked.

Settings (the PG_ name wins over the older one):
    PG_CHECKER_URL / OLLAMA_URL        the Ollama server, default http://127.0.0.1:11434
    PG_CHECKER_MODEL / OLLAMA_MODEL    the model, default qwen3.5:4b
    PG_CHECKER_ALLOW_REMOTE=true       accept a host that does not look local. Only for an endpoint
                                       you run yourself behind a public-looking name.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import threading
import time
import warnings
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.engine.rules import RawSpan

LOW = float(os.environ.get("ESCALATE_LOW", "0.50"))
HIGH = float(os.environ.get("ESCALATE_HIGH", "0.85"))
CONTEXT_CHARS = 200
TIMEOUT_S = float(os.environ.get("ESCALATE_TIMEOUT", "30"))
_TYPES = sorted(t.value for t in EntityType)

SCHEMA = {
    "type": "object",
    "properties": {"is_pii": {"type": "boolean"}, "type": {"type": "string", "enum": _TYPES}},
    "required": ["is_pii", "type"],
}

PROMPT = (
    "You check one candidate from a personal-data detector in a bank or insurance customer letter.\n"
    "The candidate is marked with <<< and >>> inside the excerpt.\n"
    "Answer is_pii=true if the marked text is personal data about a person (a person's name, home address, "
    "date of birth, or an identifier tied to a person). Answer is_pii=false for company or product names, "
    "team names, greetings, common words, dates that are not a birth date, amounts and order or ticket numbers.\n"
    "type is one of: " + ", ".join(_TYPES) + ".\n\nExcerpt:\n{excerpt}"
)


@dataclass
class Stats:
    escalated: int = 0
    confirmed: int = 0
    unmasked: int = 0
    failed_closed: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, outcome: str) -> None:
        with self.lock:
            self.escalated += 1
            setattr(self, outcome, getattr(self, outcome) + 1)


STATS = Stats()

# Verdicts already given, so the same candidate in the same context is asked once. The key is a
# salted SHA-256 of the excerpt, never the excerpt: original text must not sit in a long-lived cache.
# Least recently used entries are dropped beyond CACHE_MAX, so a long-running process stays bounded.
CACHE_MAX = 2048
_CACHE_SALT = os.urandom(16)
_cache: OrderedDict[str, bool | None] = OrderedDict()
_cache_lock = threading.Lock()

Judge = Callable[[str], "bool | None"]


def _cache_key(excerpt: str) -> str:
    return hashlib.sha256(_CACHE_SALT + excerpt.encode("utf-8", "surrogatepass")).hexdigest()


# ---------------------------------------------------------------- where the checker is
def _first_env(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


# Read once at import, and kept as plain module values so the POC and the tests can set them.
# PG_CHECKER_URL and PG_CHECKER_MODEL are also read again on every call (see checker_url), so setting
# them after import works too.
OLLAMA_URL = _first_env("PG_CHECKER_URL", "OLLAMA_URL") or "http://127.0.0.1:11434"
OLLAMA_MODEL = _first_env("PG_CHECKER_MODEL", "OLLAMA_MODEL") or "qwen3.5:4b"

# If the configured model is not pulled, use the closest installed Qwen3.5 (4b first, then 2b as the
# CPU fallback). Never a model from another family without the user choosing it.
OLLAMA_FALLBACKS = ("qwen3.5:4b", "qwen3.5:2b", "qwen3.5:9b", "qwen3.5:0.8b")

_LAST_OLLAMA: tuple[float, str] | None = None
OLLAMA_REMEMBER_SECONDS = 120.0


def checker_url() -> str:
    """The checker endpoint: PG_CHECKER_URL if set, else the value read at import (OLLAMA_URL)."""
    return (_first_env("PG_CHECKER_URL") or OLLAMA_URL).rstrip("/")


def _configured_model() -> str:
    return _first_env("PG_CHECKER_MODEL") or OLLAMA_MODEL


def allow_remote() -> bool:
    return os.environ.get("PG_CHECKER_ALLOW_REMOTE", "").strip().lower() == "true"


_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",  # loopback
        "10.0.0.0/8",  # private ranges
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",  # link-local
        "::1/128",
        "fc00::/7",  # unique local
        "fe80::/10",  # link-local
    )
)
# A bare number is an IP address written another way ("134744072", "0x7f000001"), not a host name.
_NUMERIC_HOST = re.compile(r"(?:0x[0-9a-f]*|[0-9]+)", re.I)


def endpoint_is_local(url: str) -> bool:
    """True when the URL's host is plainly inside your own network, judged from the text alone.

    Local means: a loopback, private-range or link-local IP address; `localhost`; a single-label
    name such as `ollama` (a container or a machine on your network); or a name ending in `.local`
    or `.internal`. Anything else, and anything that cannot be read, is not local.

    No DNS lookup is made: a lookup would itself tell a resolver the host name, and its answer can
    change between the check and the call. The cost is that a name is trusted by its shape. A
    single-label or `.internal` name that your own resolver points at a public address is not caught.
    """
    # httpx parses the URL here because httpx makes the call: the host checked is the host contacted.
    if "\\" in url or any(c.isspace() for c in url) or url.count("@") > 1:
        return False
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError, TypeError):
        return False
    host = parsed.host
    if parsed.scheme not in ("http", "https") or not host:
        return False
    host = host.rstrip(".").lower()
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])  # drop an IPv6 zone such as %eth0
    except ValueError:
        address = None
    if address is not None:
        mapped = getattr(address, "ipv4_mapped", None)
        if mapped is not None:
            address = mapped
        return any(address.version == net.version and address in net for net in _LOCAL_NETWORKS)
    if host == "localhost" or host.endswith(".localhost"):
        return True
    labels = host.split(".")
    if any(not label for label in labels):
        return False
    if len(labels) == 1:
        return _NUMERIC_HOST.fullmatch(host) is None
    return labels[-1] in ("local", "internal")


_warned_remote = False


def _endpoint_allowed() -> bool:
    """The locality check for the configured endpoint. Warns once per process when it refuses."""
    global _warned_remote
    if allow_remote() or endpoint_is_local(checker_url()):
        return True
    if not _warned_remote:
        _warned_remote = True
        warnings.warn(
            "PG_CHECKER_URL (or OLLAMA_URL) does not point at a local host, so the checker LLM is not "
            "used and uncertain details stay masked. The checker is sent original text: point it at an "
            "endpoint inside your network, or set PG_CHECKER_ALLOW_REMOTE=true if this one is yours.",
            RuntimeWarning,
            stacklevel=3,
        )
    return False


def _get(url: str) -> dict[str, Any] | None:
    try:
        r = httpx.get(url, timeout=1.5, trust_env=False)  # never through a proxy from the environment
        data = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _pick_model(tags: dict[str, Any]) -> str | None:
    models = tags.get("models")
    installed = {m.get("name") for m in models if isinstance(m, dict)} if isinstance(models, list) else set()
    for name in (_configured_model(), *OLLAMA_FALLBACKS):
        if name in installed:
            return name
    return None


def ollama_model() -> str | None:
    """The Ollama model that will be used, or None if Ollama or every candidate is missing.

    A busy Ollama (writing a reply on CPU) can miss the 1.5 s status call. A model seen working in the
    last two minutes is still used then, so a slow status call does not switch the checker off.
    """
    global OLLAMA_MODEL, _LAST_OLLAMA
    tags = _get(f"{checker_url()}/api/tags")
    if not tags:
        if _LAST_OLLAMA and time.monotonic() - _LAST_OLLAMA[0] < OLLAMA_REMEMBER_SECONDS:
            return _LAST_OLLAMA[1]
        return None
    name = _pick_model(tags)
    if name is not None:
        OLLAMA_MODEL = name
        _LAST_OLLAMA = (time.monotonic(), name)
    return name


def checker_status() -> str:
    """The checker's state in one word, for /health and `privacy-gateway doctor`.

    ready           the endpoint answers and a usable model is installed
    refused_remote  the endpoint is not local and PG_CHECKER_ALLOW_REMOTE is not true; nothing is sent
    unreachable     the endpoint did not answer its status call
    no_model        the endpoint answers, but neither the configured model nor a fallback is installed

    Makes one short status request (never for refused_remote). No text is sent.
    """
    if not _endpoint_allowed():
        return "refused_remote"
    tags = _get(f"{checker_url()}/api/tags")
    if not tags:
        return "unreachable"
    return "ready" if _pick_model(tags) is not None else "no_model"


def _excerpt(text: str, s: RawSpan) -> str:
    left = text[max(0, s.start - CONTEXT_CHARS) : s.start]
    right = text[s.end : s.end + CONTEXT_CHARS]
    return f"{left}<<<{text[s.start : s.end]}>>>{right}"


def ollama_judge(excerpt: str) -> bool | None:
    """True / False from the local model, or None for any failure (caller keeps the mask).

    The excerpt is original text. Nothing is sent, not even the status call, unless the endpoint
    passes the locality check.
    """
    if not _endpoint_allowed():
        return None
    model = ollama_model()
    if model is None:
        return None
    try:
        resp = httpx.post(
            f"{checker_url()}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": PROMPT.format(excerpt=excerpt)}],
                "format": SCHEMA,
                "think": False,
                "stream": False,
                "keep_alive": "30m",
                "options": {"temperature": 0, "num_predict": 40},
            },
            timeout=TIMEOUT_S,
            # Original text goes straight to the checked host: no proxy from the environment, and
            # (httpx default) no redirect is followed to another host.
            trust_env=False,
        )
        resp.raise_for_status()
        data = json.loads(resp.json()["message"]["content"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("is_pii"), bool) or data.get("type") not in _TYPES:
        return None
    return bool(data["is_pii"])


def escalate(text: str, spans: list[RawSpan], judge: Judge | None = None) -> list[RawSpan]:
    """Apply the LLM check to C's merged spans. Returns the spans that stay masked."""
    judge = judge or ollama_judge
    kept: list[RawSpan] = []
    for s in spans:
        if s.source != "model" or not (LOW <= s.score < HIGH):
            kept.append(s)
            continue
        excerpt = _excerpt(text, s)
        key = _cache_key(excerpt)  # the excerpt already carries the marked candidate
        with _cache_lock:
            cached = key in _cache
            verdict = _cache.get(key)
            if cached:
                _cache.move_to_end(key)
        if not cached:
            verdict = judge(excerpt)
            with _cache_lock:
                _cache[key] = verdict
                _cache.move_to_end(key)
                while len(_cache) > CACHE_MAX:
                    _cache.popitem(last=False)
        if verdict is None:
            STATS.add("failed_closed")
            kept.append(s)
        elif verdict:
            STATS.add("confirmed")
            kept.append(RawSpan(s.start, s.end, s.type, s.score, "llm", s.validated))
        else:
            STATS.add("unmasked")
    return kept
