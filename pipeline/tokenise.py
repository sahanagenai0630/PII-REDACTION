"""Tokeniser (spans -> placeholders) and restorer (placeholders -> values).

Same value in one request -> same placeholder: "Rajesh Kumar" twice is [NAME_1] twice.
Values are compared after light canonicalisation (case, spaces, hyphens), so
"7394 2618 0533" and "739426180533" share a placeholder.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from contracts.entities import LABEL_TYPES, placeholder
from contracts.span import Span


def _canon(span: Span) -> str:
    t = span.text
    if span.type.value in ("NAME", "ADDRESS"):
        return " ".join(t.lower().split())
    return re.sub(r"[\s\-./]", "", t).upper()


@dataclass
class Redaction:
    redacted_text: str
    mapping: dict[str, str]  # placeholder -> original value
    span_tokens: list[str]  # placeholder for each span, in start order


def redact(text: str, spans: list[Span]) -> Redaction:
    counters: dict[str, int] = {}
    by_value: dict[tuple[str, str], str] = {}
    mapping: dict[str, str] = {}
    tokens: list[str] = []
    spans = sorted(spans, key=lambda x: x.start)
    for s in spans:
        tmp = placeholder(s.type, 1)
        label = tmp[1:].rsplit("_", 1)[0]
        key = (label, _canon(s))
        if key not in by_value:
            counters[label] = counters.get(label, 0) + 1
            tok = placeholder(s.type, counters[label])
            by_value[key] = tok
            mapping[tok] = s.text
        tokens.append(by_value[key])
    out, pos = [], 0
    for s, tok in zip(spans, tokens):
        out.append(text[pos : s.start])
        out.append(tok)
        pos = s.end
    out.append(text[pos:])
    return Redaction("".join(out), mapping, tokens)


_LABELS = sorted(LABEL_TYPES, key=len, reverse=True)
# Tolerant: [NAME_1], NAME_1, [name 1], [ NAME-1 ], (NAME_1), {NAME_1}
TOLERANT_RE = re.compile(
    r"(?:[\[\(\{<]\s*)?\b(" + "|".join(_LABELS) + r")[ _\-]?(\d{1,3})\b(?:\s*[\]\)\}>])?",
    re.I,
)


@dataclass
class Restoration:
    restored_text: str
    restored: list[str] = field(default_factory=list)
    unrestored: list[str] = field(default_factory=list)  # in the map but not found in the reply
    invented: list[str] = field(default_factory=list)  # placeholder-shaped, not in the map: flagged, never guessed


def restore(text: str, mapping: dict[str, str]) -> Restoration:
    restored: set[str] = set()
    invented: set[str] = set()

    def sub(m: re.Match[str]) -> str:
        tok = f"[{m.group(1).upper()}_{int(m.group(2))}]"
        if tok in mapping:
            restored.add(tok)
            return mapping[tok]
        invented.add(tok)
        return m.group(0)

    out = TOLERANT_RE.sub(sub, text)
    return Restoration(
        restored_text=out,
        restored=sorted(restored),
        unrestored=sorted(set(mapping) - restored),
        invented=sorted(invented),
    )
