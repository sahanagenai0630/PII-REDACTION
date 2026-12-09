"""Tokeniser (spans -> placeholders) and restorer (placeholders -> values).

Same value in one request -> same placeholder: "Rajesh Kumar" twice is [NAME_1] twice.
Values are compared after light canonicalisation, and how light depends on the type (`_canon`):
"7394 2618 0533" and "739426180533" share a placeholder, because the separators in a number carry
nothing. In an email address, a UPI handle or a date every character counts, so a.nair@example.com
and an.air@example.com get two placeholders, and so do 1/12/1990 and 11/2/1990. Sharing one would
put the first value where the second was written when the reply is restored.

Placeholder injection: a letter can already contain placeholder-looking text ("[NAME_1]"), by accident
or on purpose. If our own numbering reused that number, the LLM would echo it and the restorer would
put a real person's value where the customer wrote a literal token. So numbers already present in the
letter are reserved: our placeholders skip them, and the literal token is left alone on restore (it is
not in the map, so it is reported as invented and never filled in).

Several texts can share one numbering (a `Scope`: every message of one chat request). Then the same
care is needed across texts, not only inside one:

- a number a customer typed in an earlier text stays reserved for the whole scope, so a later real
  value never takes it;
- a literal token in a later text whose number has already been given to a real value is itself
  replaced by a fresh placeholder that maps back to the literal text. The LLM never sees two different
  things under one token, and restoring returns exactly what the customer wrote.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from privacy_gateway.contracts.entities import LABEL_TYPES, placeholder
from privacy_gateway.contracts.span import Span


def _canon(span: Span) -> str:
    """The form under which two written values count as the same value."""
    t = span.text
    kind = span.type.value
    if kind in ("NAME", "ADDRESS", "DOB"):
        return " ".join(t.lower().split())  # case and spacing only: a separator in a date has a position
    if kind in ("EMAIL", "UPI"):
        return "".join(t.split()).casefold()  # case only: a dot or a hyphen makes another mailbox
    return re.sub(r"[\s\-./]", "", t).upper()  # numbers and codes: grouping carries nothing


@dataclass
class Redaction:
    redacted_text: str
    mapping: dict[str, str]  # placeholder -> original value
    span_tokens: list[str]  # placeholder for each span, in start order
    # redacted_text with the caller's `blank` ranges replaced by spaces; equal to redacted_text without them
    scan_text: str = ""


_LABELS = sorted(LABEL_TYPES, key=len, reverse=True)
_LABEL_ALT = "|".join(_LABELS)
# Tolerant forms (project brief, restorer): [NAME_1], NAME_1, [name_1], [NAME 1], [ NAME_1 ], (NAME-1), {NAME_1}.
# Without brackets only the underscore form counts, so ordinary prose ("claim 1 of 2") is never touched.
# Markdown-escaped forms count too: an LLM answering in Markdown writes \[NAME\_1\] or [NAME\_1].
TOLERANT_RE = re.compile(
    rf"\\?[\[\(\{{<]\s*({_LABEL_ALT})(?:\\?_|[ \-])?(\d{{1,3}})\s*\\?[\]\)\}}>]"
    rf"|(?<![A-Za-z0-9_])({_LABEL_ALT})\\?_(\d{{1,3}})(?![0-9])",
    re.I,
)
# Any canonical-looking token, whatever its label: used to flag labels the model invented.
ANY_TOKEN_RE = re.compile(r"\[([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*?)_([0-9]{1,3})\]")
# A placeholder with no number, e.g. "[NAME]": it could mean any of this request's names.
BARE_RE = re.compile(rf"[\[\{{<]\s*({_LABEL_ALT})\s*[\]\}}>]", re.I)
# Half a placeholder: an opening bracket and a label that stops at the underscore ("[NAME_"), or a
# reply that ends inside a token ("... [NA"). A cut-off stream or a careless model leaves these.
_HALF_OPEN_RE = re.compile(rf"\\?[\[\{{<]\s*(?:{_LABEL_ALT})\\?_(?![0-9A-Za-z_])", re.I)
_CUT_OFF_RE = re.compile(r"\\?[\[\{<]\s*([A-Za-z]{1,12})(\\?_)?$")
_OPENERS, _CLOSERS = "[{<", "]}>"


def _match_token(m: re.Match[str]) -> tuple[str, int]:
    label = m.group(1) or m.group(3)
    number = m.group(2) or m.group(4)
    return label.upper(), int(number)


def _literal_tokens(text: str, spans: list[Span]) -> list[re.Match[str]]:
    """Placeholder-shaped text outside every span. `spans` must be sorted by start and not overlap.

    Both lists are in text order, so one pass with two pointers is enough: a letter with thousands of
    spans and thousands of typed tokens costs their sum, not their product.
    """
    out: list[re.Match[str]] = []
    i = 0
    for m in TOLERANT_RE.finditer(text):
        while i < len(spans) and spans[i].end <= m.start():
            i += 1
        if i < len(spans) and spans[i].start < m.end():
            continue
        out.append(m)
    return out


def _reserved_numbers(text: str, spans: list[Span]) -> dict[str, set[int]]:
    """Placeholder numbers that already appear in the letter outside any detected span."""
    reserved: dict[str, set[int]] = {}
    for m in _literal_tokens(text, _merge_overlaps(sorted(spans, key=lambda s: s.start))[0]):
        label, n = _match_token(m)
        reserved.setdefault(label, set()).add(n)
    return reserved


def _merge_overlaps(spans: list[Span]) -> tuple[list[Span], list[int]]:
    """Join spans that overlap into one, so substitution never copies or drops a character.

    Returns the joined spans and, for each input span, the index of the joined span it went into.
    The joined span takes the type of its longest member (the earliest on a tie). `detect()` never
    returns overlaps; a caller's own detector or a hand-built list can.
    """
    merged: list[Span] = []
    owner: list[int] = []
    best: Span | None = None  # the longest member of the group being built
    for s in spans:
        if best is not None and s.start < merged[-1].end:
            last = merged[-1]
            if s.end - s.start > best.end - best.start:
                best = s
            # text is filled in by the caller, which has the full text; "" marks a joined span
            merged[-1] = best.model_copy(update={"start": last.start, "end": max(last.end, s.end), "text": ""})
        else:
            merged.append(s)
            best = s
        owner.append(len(merged) - 1)
    return merged, owner


@dataclass
class Scope:
    """Placeholder numbering shared by every letter in one prompt group (project brief, tokeniser).

    With a shared scope, [NAME_1] means one person across all the letters, so two letters in one
    prompt can never both have a different [NAME_1]. `reserved` holds the numbers typed literally in
    any text seen so far: they stay off limits for the rest of the scope.
    """

    counters: dict[str, int] = field(default_factory=dict)
    by_value: dict[tuple[str, str], str] = field(default_factory=dict)
    mapping: dict[str, str] = field(default_factory=dict)
    reserved: dict[str, set[int]] = field(default_factory=dict)

    def _next(self, label: str) -> int:
        n = self.counters.get(label, 0) + 1
        taken = self.reserved.get(label, ())
        while n in taken:
            n += 1
        self.counters[label] = n
        return n


def redact(
    text: str, spans: list[Span], scope: Scope | None = None, *, blank: list[tuple[int, int]] | None = None
) -> Redaction:
    """Replace spans with placeholders. Pass the same `scope` for letters that share one prompt.

    `blank` lists (start, end) ranges of the original text that the caller chose to leave visible
    (policy). They stay in `redacted_text`; in `scan_text` they are spaces, for the hold decision.
    """
    scope = scope if scope is not None else Scope()
    ordered = sorted(spans, key=lambda x: x.start)
    merged, owner = _merge_overlaps(ordered)
    if len(merged) != len(ordered):
        merged = [s if s.text else s.model_copy(update={"text": text[s.start : s.end]}) for s in merged]

    # Literal tokens typed into this text. A number nobody holds yet is reserved; a number already
    # given to a real value earlier in the scope cannot stay as written, so the literal is masked too.
    clashes: list[re.Match[str]] = []
    for m in _literal_tokens(text, merged):
        label, n = _match_token(m)
        if f"[{label}_{n}]" in scope.mapping:
            clashes.append(m)
        else:
            scope.reserved.setdefault(label, set()).add(n)

    pieces: list[tuple[int, int, str]] = []
    merged_tokens: list[str] = []
    for s in merged:
        label = placeholder(s.type, 1)[1:].rsplit("_", 1)[0]
        key = (label, _canon(s))
        if key not in scope.by_value:
            tok = placeholder(s.type, scope._next(label))
            scope.by_value[key] = tok
            scope.mapping[tok] = s.text
        merged_tokens.append(scope.by_value[key])
        pieces.append((s.start, s.end, scope.by_value[key]))
    for m in clashes:
        label, _ = _match_token(m)
        key = (label, "\x00literal:" + m.group(0))
        if key not in scope.by_value:
            tok = f"[{label}_{scope._next(label)}]"
            scope.by_value[key] = tok
            scope.mapping[tok] = m.group(0)
        pieces.append((m.start(), m.end(), scope.by_value[key]))
    if clashes:
        pieces.sort()

    out, pos = [], 0
    for start, end, tok in pieces:
        out.append(text[pos:start])
        out.append(tok)
        pos = end
    out.append(text[pos:])
    redacted = "".join(out)

    scan = redacted
    if blank:
        chars = list(text)
        for b0, b1 in blank:
            chars[b0:b1] = " " * (min(b1, len(chars)) - b0)
        hidden = "".join(chars)
        out, pos = [], 0
        for start, end, tok in pieces:
            out.append(hidden[pos:start])
            out.append(tok)
            pos = end
        out.append(hidden[pos:])
        scan = "".join(out)
    return Redaction(redacted, dict(scope.mapping), [merged_tokens[i] for i in owner], scan)


@dataclass
class Restoration:
    restored_text: str
    restored: list[str] = field(default_factory=list)
    unrestored: list[str] = field(default_factory=list)  # in the map but not found in the reply
    invented: list[str] = field(default_factory=list)  # placeholder-shaped, not in the map: flagged, never guessed
    ambiguous: list[str] = field(default_factory=list)  # no number ("[NAME]"): could be anyone, never guessed
    leftover: list[str] = field(
        default_factory=list
    )  # half a placeholder ("[NAME_1", "[NAME_"): the reply was cut or mangled


def _leftovers(text: str) -> set[str]:
    """Half placeholders in a reply: a bracket on one side only, a label with no number, a cut-off end.

    "[NAME_1" still restores (the bare form NAME_1 is a tolerant form), but the stray bracket shows the
    reply was cut or rewritten, so it is reported and the result does not count as complete.
    """
    found: set[str] = set()
    for m in TOLERANT_RE.finditer(text):
        if m.group(3) is None:
            continue
        a, b = m.start(), m.end()
        escaped = text[b : b + 1] == "\\"
        opened = a > 0 and text[a - 1] in _OPENERS
        closed = text[b + escaped : b + escaped + 1] in _CLOSERS if b + escaped < len(text) else False
        if opened and not closed:
            found.add(text[a - 1 : b])
        elif closed and not opened:
            found.add(text[a : b + escaped + 1])
    for m in _HALF_OPEN_RE.finditer(text):
        found.add(m.group(0))
    cut = _CUT_OFF_RE.search(text)
    if cut and any(label.startswith(cut.group(1).upper()) for label in _LABELS):
        if cut.group(2) or cut.group(1).isupper():
            found.add(cut.group(0))
    return found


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
        leftover=sorted(_leftovers(text)),
    )
