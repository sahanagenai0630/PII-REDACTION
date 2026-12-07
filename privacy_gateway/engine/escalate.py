"""System D: hybrid (C) plus a local LLM double-check on the uncertain band (docs/project_brief.md 4, escalation).

Model spans with LOW <= score < HIGH go to a local Qwen3.5 model through Ollama, with about 200
characters of context either side, thinking off, and a fixed JSON schema:

    {"is_pii": bool, "type": "<ENTITY>"}

Outcomes, all fail closed (hard rule 5):
- valid JSON, is_pii true          -> kept masked; source becomes "llm" (the LLM confirmed it)
- valid JSON, is_pii false         -> unmasked (the only way D differs from C: fewer false masks)
- timeout, invalid JSON, unknown type, Ollama down -> kept masked, source stays "model"

Spans outside the band are left exactly as C has them. The LLM runs on this machine; nothing here
reaches the internet (the context sent to Ollama is the original letter, so it must stay local).
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from privacy_gateway.contracts.entities import POC_TYPES
from privacy_gateway.engine import llm
from privacy_gateway.engine.rules import RawSpan

LOW = float(os.environ.get("ESCALATE_LOW", "0.50"))
HIGH = float(os.environ.get("ESCALATE_HIGH", "0.85"))
CONTEXT_CHARS = 200
TIMEOUT_S = float(os.environ.get("ESCALATE_TIMEOUT", "30"))
# The POC's types only: the prompt and schema stay exactly as frozen at G2 when the MVP adds types.
_TYPES = sorted(t.value for t in POC_TYPES)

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
_cache: dict[tuple[str, str], bool | None] = {}
_cache_lock = threading.Lock()

Judge = Callable[[str], "bool | None"]


def _excerpt(text: str, s: RawSpan) -> str:
    left = text[max(0, s.start - CONTEXT_CHARS) : s.start]
    right = text[s.end : s.end + CONTEXT_CHARS]
    return f"{left}<<<{text[s.start : s.end]}>>>{right}"


def ollama_judge(excerpt: str) -> bool | None:
    """True / False from the local model, or None for any failure (caller keeps the mask)."""
    model = llm.ollama_model()
    if model is None:
        return None
    try:
        resp = httpx.post(
            f"{llm.OLLAMA_URL}/api/chat",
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
        key = (text[s.start : s.end], excerpt)
        with _cache_lock:
            cached = key in _cache
            verdict = _cache.get(key)
        if not cached:
            verdict = judge(excerpt)
            with _cache_lock:
                _cache[key] = verdict
        if verdict is None:
            STATS.add("failed_closed")
            kept.append(s)
        elif verdict:
            STATS.add("confirmed")
            kept.append(RawSpan(s.start, s.end, s.type, s.score, "llm", s.validated))
        else:
            STATS.add("unmasked")
    return kept
