"""The real pipeline behind the gateway ports (api/ports.py).

`PipelineDetector` runs Suraj's detection pipeline (privacy_gateway/engine/detect.py: systems A, B, C), the
tokeniser, the in-memory AES-256-GCM vault and the hold logic. `PipelineProxy` calls the LLM
adapter (privacy_gateway/engine/llm.py), which re-scans every outgoing prompt and blocks on any structured ID.

The gateway still holds no model code of its own: it only talks to these two objects, exactly as it
talked to the stubs. Model work runs in a worker thread so the event loop stays responsive.

Held letters are kept in memory for the review screen (`ReviewQueue`). Like the vault, the queue
lives only inside this process, expires after 24 hours and is never logged.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from uuid import UUID

from api.ports import UnknownRequestError
from privacy_gateway.contracts import ComponentStatus, RedactRequest, RedactResponse, RestoreResponse, Task
from privacy_gateway.contracts.api import HoldReason, RedactedSpan, System
from privacy_gateway.contracts.span import Lang
from privacy_gateway.engine import llm
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import detect, guess_lang
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.tokenise import Scope, redact, restore
from privacy_gateway.engine.vault import SqliteVault, Vault, open_vault

BUILT_SYSTEMS = frozenset({System.A, System.B, System.C, System.D})
QUEUE_TTL_SECONDS = 24 * 3600
_MAX_GROUPS = 1000


class SystemNotBuiltError(Exception):
    """Systems D and B-LLM are planned but not built; the gateway answers 422, never a fallback."""


class EgressBlockedError(Exception):
    def __init__(self, types: list[str]) -> None:
        super().__init__("blocked")
        self.types = types


class LlmUnavailableError(Exception):
    """The chosen LLM did not answer. Nothing is retried with other text."""


@dataclass
class HeldLetter:
    request_id: UUID
    system: System
    lang: Lang
    text: str
    redacted_text: str
    spans: list[RedactedSpan]
    reasons: list[HoldReason]
    leftovers: list[str]
    created_at: float = field(default_factory=time.time)
    status: str = "held"  # held -> approved | rejected


class ReviewQueue:
    def __init__(self) -> None:
        self._items: OrderedDict[UUID, HeldLetter] = OrderedDict()
        self._lock = threading.Lock()

    def add(self, item: HeldLetter) -> None:
        with self._lock:
            self._purge()
            self._items[item.request_id] = item

    def get(self, request_id: UUID) -> HeldLetter | None:
        with self._lock:
            self._purge()
            return self._items.get(request_id)

    def pending(self) -> list[HeldLetter]:
        with self._lock:
            self._purge()
            return [i for i in reversed(self._items.values()) if i.status == "held"]

    def counts(self) -> dict[str, int]:
        with self._lock:
            self._purge()
            out = {"held": 0, "approved": 0, "rejected": 0}
            for i in self._items.values():
                out[i.status] = out.get(i.status, 0) + 1
            return out

    def _purge(self) -> None:
        cutoff = time.time() - QUEUE_TTL_SECONDS
        for rid in [r for r, i in self._items.items() if i.created_at < cutoff]:
            del self._items[rid]


class PipelineDetector:
    def __init__(self, vault: Vault | SqliteVault | None = None, queue: ReviewQueue | None = None) -> None:
        self.vault = vault or open_vault()
        self.queue = queue or ReviewQueue()
        self._groups: OrderedDict[str, Scope] = OrderedDict()
        self._group_lock = threading.Lock()

    def _scope(self, group_id: str | None) -> Scope | None:
        if group_id is None:
            return None
        with self._group_lock:
            scope = self._groups.setdefault(group_id, Scope())
            self._groups.move_to_end(group_id)
            while len(self._groups) > _MAX_GROUPS:
                self._groups.popitem(last=False)
            return scope

    def _redact_sync(self, req: RedactRequest) -> RedactResponse:
        if req.system not in BUILT_SYSTEMS:
            raise SystemNotBuiltError
        lang = req.lang_hint or Lang(guess_lang(req.text))
        spans, _ = detect(req.text, req.system.value, lang.value)
        red = redact(req.text, spans, self._scope(req.group_id))
        request_id = UUID(self.vault.put(red.mapping))
        out_spans = [
            RedactedSpan(**s.model_dump(), placeholder=tok) for s, tok in zip(spans, red.span_tokens, strict=True)
        ]
        hold = decide(spans, red.redacted_text, lang)
        if hold.held:
            self.queue.add(
                HeldLetter(
                    request_id=request_id,
                    system=req.system,
                    lang=lang,
                    text=req.text,
                    redacted_text=red.redacted_text,
                    spans=out_spans,
                    reasons=hold.reasons,
                    leftovers=hold.leftovers,
                )
            )
        return RedactResponse(
            request_id=request_id,
            redacted_text=red.redacted_text,
            spans=out_spans,
            held=hold.held,
            hold_reasons=hold.reasons,
        )

    async def redact(self, req: RedactRequest) -> RedactResponse:
        return await asyncio.to_thread(self._redact_sync, req)

    async def restore(self, request_id: UUID, text: str) -> RestoreResponse:
        mapping = self.vault.get(str(request_id))
        if mapping is None:
            raise UnknownRequestError
        r = restore(text, mapping)
        return RestoreResponse(
            restored_text=r.restored_text,
            restored=r.restored,
            unrestored=r.unrestored,
            invented=r.invented,
            ambiguous=r.ambiguous,
        )

    async def health(self) -> dict[str, ComponentStatus]:
        ollama = await asyncio.to_thread(llm.ollama_available)
        return {
            "detector": ComponentStatus.OK,
            "model": ComponentStatus.OK if model_det.is_loaded() else ComponentStatus.DEGRADED,
            "ollama": ComponentStatus.OK if ollama else ComponentStatus.DOWN,
            # encrypted either way; in memory loses every map on restart, so only the persistent store is "ok"
            "vault": ComponentStatus.OK if getattr(self.vault, "persistent", False) else ComponentStatus.DEGRADED,
        }


class PipelineProxy:
    def __init__(self) -> None:
        self.last_provider: str | None = None

    def _complete_sync(self, redacted_text: str, task: Task) -> str:
        try:
            reply, provider = llm.complete(task.value, redacted_text)
        except llm.EgressBlocked as e:
            raise EgressBlockedError(e.types) from None
        except llm.SyntheticOnlyRequired:
            raise
        except Exception as e:  # network or model failure: surface it, never retry with other text
            raise LlmUnavailableError(type(e).__name__) from None
        self.last_provider = provider
        return reply

    async def complete(self, request_id: UUID, redacted_text: str, task: Task) -> str:
        return await asyncio.to_thread(self._complete_sync, redacted_text, task)

    async def health(self) -> ComponentStatus:
        provider = await asyncio.to_thread(llm.choose_provider)
        return ComponentStatus.DEGRADED if provider == "stub" else ComponentStatus.OK

    async def describe(self) -> dict[str, str]:
        provider = await asyncio.to_thread(llm.choose_provider)
        where = "outside the network" if provider == "gemini" else "on this machine"
        return {"provider": provider, "label": llm.describe(provider), "where": where}


def new_request_id() -> UUID:
    return uuid.uuid4()
