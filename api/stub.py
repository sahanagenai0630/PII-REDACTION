"""Stub pipeline for the gateway skeleton. NOT a detection system.

It exists so the API, its contract tests and the demo UI can run end to end
before the real detector, vault and LLM proxy are built. It is deliberately tiny
and is not system A: it knows three patterns (PAN shape, Indian mobile, email),
ignores the `system` field, keeps its placeholder map in memory, and restores
only canonical placeholders. /health reports every component as degraded or down
while the stub is in use, so nobody mistakes it for the real pipeline.

All values in tests and fixtures that pass through it are synthetic.
"""

from __future__ import annotations

import re
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from uuid import UUID

from api.ports import RestoreAuditRow, UnknownRequestError
from privacy_gateway.contracts import (
    LABEL_TYPES,
    PLACEHOLDER_LABEL,
    ComponentStatus,
    EntityType,
    Lang,
    RedactedSpan,
    RedactRequest,
    RedactResponse,
    RestoreResponse,
    Source,
    Task,
    placeholder,
)

_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
_PHONE_IN = re.compile(r"(?<![\d+])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])")

_CANONICAL = re.compile(r"\[([A-Z]+(?:_[A-Z]+)*)_([1-9][0-9]*)\]")
_NO_NUMBER = re.compile(r"\[([A-Z]+(?:_[A-Z]+)*)\]")

_MAX_REQUESTS = 1000  # in-memory only; the real vault expires rows after 24h


def _norm(t: EntityType, value: str) -> str:
    if t is EntityType.NAME or t is EntityType.ADDRESS:
        return " ".join(value.casefold().split())
    return re.sub(r"[\s-]", "", value).upper()


@dataclass
class _Scope:
    """Placeholder numbering shared by one request, or by every request in a group."""

    counters: dict[str, int] = field(default_factory=dict)
    by_value: dict[tuple[str, str], str] = field(default_factory=dict)
    values: dict[str, str] = field(default_factory=dict)  # placeholder -> real value (memory only)

    def token_for(self, t: EntityType, value: str) -> str:
        label = PLACEHOLDER_LABEL[t]
        key = (label, _norm(t, value))
        if key not in self.by_value:
            n = self.counters.get(label, 0) + 1
            self.counters[label] = n
            tok = placeholder(t, n)
            self.by_value[key] = tok
            self.values[tok] = value
        return self.by_value[key]


class StubDetector:
    def __init__(self) -> None:
        self._requests: OrderedDict[UUID, _Scope] = OrderedDict()
        self._groups: dict[str, _Scope] = {}

    @staticmethod
    def _find(text: str, lang: Lang) -> list[tuple[int, int, EntityType, bool | None, float]]:
        found: list[tuple[int, int, EntityType, bool | None, float]] = []
        for m in _PAN.finditer(text):
            ok = m.group()[3] in "PCHFATBLJG"
            found.append((m.start(), m.end(), EntityType.PAN, ok, 0.99 if ok else 0.9))
        for m in _PHONE_IN.finditer(text):
            found.append((m.start(), m.end(), EntityType.PHONE_IN, True, 0.95))
        for m in _EMAIL.finditer(text):
            found.append((m.start(), m.end(), EntityType.EMAIL, True, 0.95))
        found.sort(key=lambda s: (s[0], -s[1]))
        kept: list[tuple[int, int, EntityType, bool | None, float]] = []
        for s in found:  # drop overlaps, keep the earlier/longer one
            if not kept or s[0] >= kept[-1][1]:
                kept.append(s)
        return kept

    async def redact(self, req: RedactRequest) -> RedactResponse:
        lang = req.lang_hint or Lang.EN
        request_id = uuid.uuid4()
        if req.group_id is not None:
            scope = self._groups.setdefault(req.group_id, _Scope())
        else:
            scope = _Scope()
        self._requests[request_id] = scope
        while len(self._requests) > _MAX_REQUESTS:
            self._requests.popitem(last=False)

        found = self._find(req.text, lang)
        spans = [
            RedactedSpan(
                start=s,
                end=e,
                type=t,
                text=req.text[s:e],
                source=Source.RULE,
                score=score,
                lang=lang,
                validated=ok,
                placeholder=scope.token_for(t, req.text[s:e]),
            )
            for s, e, t, ok, score in found
        ]
        redacted = req.text
        for sp in reversed(spans):  # right to left keeps earlier offsets valid
            assert sp.placeholder is not None
            redacted = redacted[: sp.start] + sp.placeholder + redacted[sp.end :]
        return RedactResponse(request_id=request_id, redacted_text=redacted, spans=spans, held=False)

    async def restore(self, request_id: UUID, text: str) -> RestoreResponse:
        scope = self._requests.get(request_id)
        if scope is None:
            raise UnknownRequestError
        restored: list[str] = []
        invented: list[str] = []

        def put_back(m: re.Match[str]) -> str:
            tok = m.group(0)
            if tok in scope.values:
                if tok not in restored:
                    restored.append(tok)
                return scope.values[tok]
            if m.group(1) in LABEL_TYPES and tok not in invented:
                invented.append(tok)  # flagged, never guessed
            return tok

        out = _CANONICAL.sub(put_back, text)
        ambiguous = sorted({m.group(0) for m in _NO_NUMBER.finditer(out) if m.group(1) in LABEL_TYPES})
        return RestoreResponse(restored_text=out, restored=restored, invented=invented, ambiguous=ambiguous)

    async def health(self) -> dict[str, ComponentStatus]:
        return {
            "detector": ComponentStatus.DEGRADED,  # stub, not the real detector
            "model": ComponentStatus.DOWN,
            "ollama": ComponentStatus.DOWN,
            "vault": ComponentStatus.DEGRADED,  # in-memory map, not the encrypted vault
        }


class StubProxy:
    """Local stand-in for the LLM proxy: writes a reply that echoes the placeholders back."""

    async def complete(self, request_id: UUID, redacted_text: str, task: Task) -> str:
        tokens = list(dict.fromkeys(m.group(0) for m in _CANONICAL.finditer(redacted_text)))
        names = [t for t in tokens if t.startswith("[NAME_")]
        others = [t for t in tokens if not t.startswith("[NAME_")]
        if task is Task.CLASSIFY_INTENT:
            return "intent: other (stub reply)"
        if task is Task.SUMMARISE:
            mentioned = ", ".join(tokens) if tokens else "no personal details"
            return f"Summary (stub reply): the customer's letter mentions {mentioned}."
        greeting = f"Dear {names[0]}" if names else "Dear Customer"
        noted = f" We have noted {', '.join(others)}." if others else ""
        return f"{greeting}, thank you for writing to us.{noted} (stub reply)"

    async def health(self) -> ComponentStatus:
        return ComponentStatus.DEGRADED  # stub, no external LLM


class MemoryAudit:
    """In-memory restore audit until the Postgres audit tables exist."""

    def __init__(self) -> None:
        self.rows: list[RestoreAuditRow] = []

    async def restore(self, row: RestoreAuditRow) -> None:
        self.rows.append(row)
