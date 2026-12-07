"""Tokeniser (spans -> placeholders) and restorer (placeholders -> values).

Same value in one request -> same placeholder: "Rajesh Kumar" twice is [NAME_1] twice.
Values are compared after light canonicalisation (case, spaces, hyphens), so
"7394 2618 0533" and "739426180533" share a placeholder.

Placeholder injection: a letter can already contain placeholder-looking text ("[NAME_1]"), by accident
or on purpose. If our own numbering reused that number, the LLM would echo it and the restorer would
put a real person's value where the customer wrote a literal token. So numbers already present in the
letter are reserved: our placeholders skip them, and the literal token is left alone on restore (it is
not in the map, so it is reported as invented and never filled in).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from privacy_gateway.contracts.entities import LABEL_TYPES, placeholder
from privacy_gateway.contracts.span import Span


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


_LABELS = sorted(LABEL_TYPES, key=len, reverse=True)
_LABEL_ALT = "|".join(_LABELS)
# Tolerant forms (docs/project_brief.md 4, restorer): [NAME_1], NAME_1, [name_1], [NAME 1], [ NAME_1 ], (NAME-1), {NAME_1}.
# Without brackets only the underscore form counts, so ordinary prose ("claim 1 of 2") is never touched.
TOLERANT_RE = re.compile(
    rf"[\[\(\{{<]\s*({_LABEL_ALT})[ _\-]?(\d{{1,3}})\s*[\]\)\}}>]|(?<![A-Za-z0-9_])({_LABEL_ALT})_(\d{{1,3}})(?![0-9])",
    re.I,
)
# Any canonical-looking token, whatever its label: used to flag labels the model invented.
ANY_TOKEN_RE = re.compile(r"\[([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*?)_([0-9]{1,3})\]")
# A placeholder with no number, e.g. "[NAME]": it could mean any of this request's names.
BARE_RE = re.compile(rf"[\[\{{<]\s*({_LABEL_ALT})\s*[\]\}}>]", re.I)


def _match_token(m: re.Match[str]) -> tuple[str, int]:
    label = m.group(1) or m.group(3)
    number = m.group(2) or m.group(4)
    return label.upper(), int(number)


def _reserved_numbers(text: str, spans: list[Span]) -> dict[str, set[int]]:
    """Placeholder numbers that already appear in the letter outside any detected span."""
    reserved: dict[str, set[int]] = {}
    for m in TOLERANT_RE.finditer(text):
        if any(s.start < m.end() and m.start() < s.end for s in spans):
            continue
        label, n = _match_token(m)
        reserved.setdefault(label, set()).add(n)
    return reserved


@dataclass
class Scope:
    """Placeholder numbering shared by every letter in one prompt group (docs/project_brief.md 4, tokeniser).

    With a shared scope, [NAME_1] means one person across all the letters, so two letters in one
    prompt can never both have a different [NAME_1].
    """

    counters: dict[str, int] = field(default_factory=dict)
    by_value: dict[tuple[str, str], str] = field(default_factory=dict)
    mapping: dict[str, str] = field(default_factory=dict)


def redact(text: str, spans: list[Span], scope: Scope | None = None) -> Redaction:
    """Replace spans with placeholders. Pass the same `scope` for letters that share one prompt."""
    scope = scope if scope is not None else Scope()
    tokens: list[str] = []
    spans = sorted(spans, key=lambda x: x.start)
    reserved = _reserved_numbers(text, spans)
    for s in spans:
        tmp = placeholder(s.type, 1)
        label = tmp[1:].rsplit("_", 1)[0]
        key = (label, _canon(s))
        if key not in scope.by_value:
            n = scope.counters.get(label, 0) + 1
            while n in reserved.get(label, ()):
                n += 1
            scope.counters[label] = n
            tok = placeholder(s.type, n)
            scope.by_value[key] = tok
            scope.mapping[tok] = s.text
        tokens.append(scope.by_value[key])
    out, pos = [], 0
    for s, tok in zip(spans, tokens):
        out.append(text[pos : s.start])
        out.append(tok)
        pos = s.end
    out.append(text[pos:])
    return Redaction("".join(out), dict(scope.mapping), tokens)


@dataclass
class Restoration:
    restored_text: str
    restored: list[str] = field(default_factory=list)
    unrestored: list[str] = field(default_factory=list)  # in the map but not found in the reply
    invented: list[str] = field(default_factory=list)  # placeholder-shaped, not in the map: flagged, never guessed
    ambiguous: list[str] = field(default_factory=list)  # no number ("[NAME]"): could be anyone, never guessed


def restore(text: str, mapping: dict[str, str]) -> Restoration:
    restored: set[str] = set()
    invented: set[str] = set()
    ambiguous: set[str] = set()

    def sub(m: re.Match[str]) -> str:
        label, n = _match_token(m)
        tok = f"[{label}_{n}]"
        if tok in mapping:
            restored.add(tok)
            return mapping[tok]
        invented.add(tok)
        return m.group(0)

    out = TOLERANT_RE.sub(sub, text)
    # Placeholder-shaped tokens with a label we never use ("[DATE_1]", "[ORDER_2]"): the model made them up.
    for m in ANY_TOKEN_RE.finditer(text):
        if m.group(0) not in mapping and m.group(1) not in LABEL_TYPES:
            invented.add(m.group(0))
    for m in BARE_RE.finditer(out):
        ambiguous.add(f"[{m.group(1).upper()}]")
    return Restoration(
        restored_text=out,
        restored=sorted(restored),
        unrestored=sorted(set(mapping) - restored),
        invented=sorted(invented),
        ambiguous=sorted(ambiguous),
    )
