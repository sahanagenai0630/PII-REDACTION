"""The component's public surface: hide private details before text reaches an LLM, put them back after.

    from privacy_gateway import Gateway, OpenAICompatible

    gw = Gateway("rules")                            # rules only: no model, IDs and contact details
    r = gw.redact("PAN ABCPN1234F, email priya.nair@example.com, mobile +91 98765 43210.")
    r.text                                           # "PAN [PAN_1], email [EMAIL_1], mobile [PHONE_1]."
    gw.guard(r)                                      # raises Held or EgressBlocked: do not send then
    gw.restore(r.request_id, "We wrote to [EMAIL_1].").text

    llm = OpenAICompatible("https://llm.example/v1", "any-model", api_key_env="LLM_API_KEY")
    gw.chat([{"role": "user", "content": "..."}], llm).text      # the three steps in one call

Names and addresses need the name model: install the [ner] extra and a model pack, then

    gw = Gateway()                                   # rules + the installed model pack
    gw.redact("Call Eleanor Whitfield on 07700 900123.").text    # "Call [NAME_1] on [PHONE_1]."

Detectors
    "hybrid"  rules for IDs, the NER model for names, addresses and dates of birth (the evaluated system C).
              Needs a model pack; without one the Gateway refuses to start, it does not quietly drop to rules.
    "rules"   rules only (system A): no model, a few megabytes. Names and addresses are NOT found
              reliably: only next to a cue phrase such as "Dear" or "Name:".
`checker=True` adds the optional second look at uncertain model detections by a local LLM (system D).
That LLM is sent the original text, so it must run inside your own network: it is the Ollama server
at PG_CHECKER_URL / PG_CHECKER_MODEL (older names OLLAMA_URL / OLLAMA_MODEL). An address outside the
local network is refused unless PG_CHECKER_ALLOW_REMOTE=true, and if the checker does not answer the
detail simply stays masked.

Fail closed: a text the hold logic is unsure about comes back with `held=True`. `chat` and
`Conversation.commit` refuse to send it (`Held`); on the manual path `guard(redacted)` refuses it too.
`guard` also raises `EgressBlocked` when an ID is still visible in text about to leave. The vault
keeps each request's placeholder map encrypted; without `vault_path` it lives in memory and is gone
when the process ends.

Every step emits an `Event` (to `on_event` and to the "privacy_gateway" logger at INFO). An event
carries counts, reason names and timings. It never carries text or values.
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, runtime_checkable

from privacy_gateway.contracts.span import Lang, Span
from privacy_gateway.engine import model as _model
from privacy_gateway.engine import rules as _rules
from privacy_gateway.engine import tokenise as _tok
from privacy_gateway.engine.detect import detect, guess_lang, guess_lang_chat
from privacy_gateway.engine.guard import GUARD_TYPES, EgressBlocked, egress_guard
from privacy_gateway.engine.hold import decide
from privacy_gateway.engine.vault import SqliteVault, _key_from_hex, open_vault
from privacy_gateway.errors import PrivacyGatewayError
from privacy_gateway.llm_client import LLM, LlmError, Message
from privacy_gateway.messages import SYSTEM_ROLES, UnsupportedMessage, guard_payload, mask_message, restore_json_with
from privacy_gateway.policy import Policy

__all__ = [
    "ChatReply",
    "Conversation",
    "EgressBlocked",
    "Event",
    "Gateway",
    "Held",
    "Redacted",
    "RestoreIncomplete",
    "Restored",
    "SYSTEM_ROLES",
    "UnknownRequest",
    "UnsupportedMessage",
    "VaultStore",
]

_SYSTEMS = {"rules": "A", "hybrid": "C"}
_LANGS = tuple(lang.value for lang in Lang)
_PROFILES = ("letters", "chat")
EVENT_KINDS = ("redacted", "held", "blocked", "restored", "forgotten")
# The two leftover kinds that belong to the unvalidated_shape_no_cue reason; the rest belong to leftover_scan.
_SHAPE_ONLY = frozenset({"aadhaar_shape_checksum_failed", "card_shape_checksum_failed"})

# Words inside a name that are not themselves a name: never masked on their own.
_NAME_PARTICLES = frozenset(
    "mr mrs miss dr prof shri smt sri kumari herr frau mme mlle sra don doña the and von van der den del dos das bin ibn".split()
)

# A capital after one of these, or at the very start, is how any sentence begins: no sign of a name.
_SENTENCE_END = ".!?:\n\r"
_OPENING = " \t\"'“‘(["
_TITLES = frozenset("mr mrs ms miss dr prof shri smt sri herr frau mme mlle sr sra st".split())
_WORD = re.compile(r"\w+")
# What joins the texts of `Conversation.mask_many` for one detector run. No rule matches across a blank line.
_JOIN = "\n\n"
# A JSON key that can stand in front of its value as a label: short, one line, letters and digits.
_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9 _.\-]{0,39}")
# One to three words without a digit, at most 40 characters: what a bare name looks like (see mask_many).
_SHORT_WORDS = re.compile(r"(?=.{1,40}\Z)[^\W\d_][^\d\s]*(?:\s[^\d\s]+){0,2}", re.S)
# How a known value may be written to count as that value again (see _KnownValues).
_ANY_CASE, _CAPITAL, _CAPITAL_INSIDE = 0, 1, 2

_log = logging.getLogger("privacy_gateway")


# ---------------------------------------------------------------- errors
class Held(RuntimeError, PrivacyGatewayError):
    """The text was masked, but the gateway is not sure everything private is hidden: a person should look.

    `reasons` and `leftovers` are names, never values. `request_id` is "" when no placeholder map
    was kept (the default for `chat` and `Conversation.commit`).
    """

    def __init__(self, reasons: list[str], leftovers: list[str], request_id: str) -> None:
        super().__init__("held for review: " + ", ".join(reasons))
        self.reasons = reasons
        self.leftovers = leftovers
        self.request_id = request_id


class UnknownRequest(KeyError, PrivacyGatewayError):
    """No placeholder map for this request id: never stored here, already forgotten, or expired."""

    def __str__(self) -> str:  # KeyError would print only the quoted id
        return "no placeholder map for this request id: it was never stored here, was forgotten, or has expired"


class RestoreIncomplete(RuntimeError, PrivacyGatewayError):
    """`restore(..., strict=True)` found placeholders it could not put back.

    `invented`, `ambiguous` and `leftover` list the placeholder-shaped pieces. The restored text is
    not attached: an error may be logged, and the text holds real values.
    """

    def __init__(self, invented: list[str], ambiguous: list[str], leftover: list[str]) -> None:
        super().__init__(
            "the text could not be restored completely: "
            f"{len(invented)} unknown, {len(ambiguous)} without a number, {len(leftover)} cut-off placeholder(s)"
        )
        self.invented = invented
        self.ambiguous = ambiguous
        self.leftover = leftover


# ---------------------------------------------------------------- events
@dataclass(frozen=True)
class Event:
    """One thing the gateway did, for metrics and audit. It holds no text and no values.

    kind          "redacted", "held", "blocked", "restored" or "forgotten"
    request_id    the placeholder map it concerns, or "" when there is none
    counts        redacted/held: details masked per entity type; blocked: the ID types still visible;
                  restored: how many placeholders were restored, unrestored, invented, ambiguous, leftover
    hold_reasons  why a text was held (also set on "redacted" when a held text was allowed through)
    leftovers     the kinds the leftover scan found
    duration_ms   time spent in the step
    """

    kind: str
    request_id: str
    counts: dict[str, int] = field(default_factory=dict)
    hold_reasons: tuple[str, ...] = ()
    leftovers: tuple[str, ...] = ()
    duration_ms: float = 0.0


# ---------------------------------------------------------------- the vault interface
@runtime_checkable
class VaultStore(Protocol):
    """What the gateway needs from a place that keeps placeholder maps.

    `put` stores a map and returns its request id (a new one unless `request_id` is given), `get`
    returns the map or None when it is unknown or expired, `delete` removes it. The built-in vaults
    encrypt with AES-256-GCM; a store of your own must protect the maps itself, because they hold
    the real values.
    """

    def put(self, mapping: dict[str, str], request_id: str | None = None) -> str: ...

    def get(self, request_id: str) -> dict[str, str] | None: ...

    def delete(self, request_id: str) -> None: ...


# ---------------------------------------------------------------- results
@dataclass(frozen=True)
class Redacted:
    """The result of `Gateway.redact`.

    text          the masked text
    request_id    key of the placeholder map in the vault; needed to restore or forget
    spans         what was found (offsets into the original text; a span's repr hides its value)
    placeholders  the placeholder of each span, in the same order
    held          True when the gateway is not sure the text is clean: do not send it unreviewed
    hold_reasons  why it is held; `leftovers` names the kinds the leftover scan saw
    lang          the language used for detection
    duration_ms   time spent masking
    """

    text: str
    request_id: str
    spans: list[Span] = field(repr=False)
    placeholders: list[str] = field(repr=False)  # the placeholder of each span, in the same order
    held: bool
    hold_reasons: list[str]
    leftovers: list[str]
    lang: str
    duration_ms: float = 0.0

    def raise_if_held(self) -> Redacted:
        """Raise `Held` when this text is held; return self otherwise, so calls can be chained."""
        if self.held:
            raise Held(list(self.hold_reasons), list(self.leftovers), self.request_id)
        return self


@dataclass(frozen=True)
class Restored:
    """The result of `Gateway.restore`. `text` holds real values, so it is left out of the repr.

    restored    placeholders that were put back
    unrestored  in this request's map, absent from the text (normal: the LLM did not mention them)
    invented    placeholder-shaped, not in the map: left as written, never guessed
    ambiguous   no number, such as "[NAME]": could be anyone, never guessed
    leftover    half a placeholder, such as "[NAME_1" or "[NAME_": the text was cut off or mangled
    complete    True when invented, ambiguous and leftover are all empty
    """

    text: str = field(repr=False)
    restored: list[str]
    unrestored: list[str]
    invented: list[str]
    ambiguous: list[str]
    leftover: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not (self.invented or self.ambiguous or self.leftover)


@dataclass(frozen=True)
class ChatReply:
    """The result of `Gateway.chat`.

    text        the LLM's reply with the real values put back (left out of the repr)
    request_id  a correlation id for logs and events; the map behind it is already forgotten
                unless `chat` was called with `keep_map=True`
    sent        exactly what the LLM received
    raw_reply   the LLM's reply before restoring
    restored    the full `Restored` result; `complete` is its `complete`
    """

    text: str = field(repr=False)
    request_id: str
    sent: list[Message] = field(repr=False)
    raw_reply: str = field(repr=False)
    restored: Restored = field(repr=False)

    @property
    def complete(self) -> bool:
        return self.restored.complete


# ---------------------------------------------------------------- small checks
def _require_text(text: object, what: str = "text") -> None:
    if not isinstance(text, str):
        raise TypeError(f"{what} must be a str, not {type(text).__name__}")


def _check_lang(lang: object) -> Lang:
    if not isinstance(lang, str) or lang not in _LANGS:
        raise ValueError("lang must be one of " + ", ".join(_LANGS))
    return Lang(lang)


def _hold_allowed(allow_held: bool | Collection[str], reasons: list[str], leftovers: list[str]) -> bool:
    """May a held text go out? True/False decide for every reason; a collection decides reason by reason.

    A reason is covered by its own name. The two reasons that come from the leftover scan are also
    covered when every leftover kind behind them is named, so `{"long_digit_run"}` lets a text with
    an order number through and still stops one that also shows an email-like string.
    """
    if isinstance(allow_held, bool):
        return allow_held
    allowed = {allow_held} if isinstance(allow_held, str) else {str(a) for a in allow_held}
    for reason in reasons:
        if reason in allowed:
            continue
        if reason == "leftover_scan":
            kinds = set(leftovers) - _SHAPE_ONLY
        elif reason == "unvalidated_shape_no_cue":
            kinds = set(leftovers) & _SHAPE_ONLY
        else:
            return False
        if not kinds or not kinds <= allowed:
            return False
    return True


def _label_prefix(label: str) -> str:
    """ "customer_name" -> "customer name: ". A key that is not a plain short word gives no label."""
    if not isinstance(label, str) or not _LABEL.fullmatch(label):
        return ""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[_.\-]+", " ", label).split()
    return " ".join(words) + ": " if words else ""


class _KnownValues:
    """The values a conversation already hides, indexed so a later text is searched in one pass.

    Each value is filed under its first word, with where that word starts in the value and how long
    the value is. A text is then read word by word: a word that starts no known value costs one
    dictionary lookup. Adding a value never rebuilds anything, so the cost of a conversation follows
    its length, not the square of the number of values it hides.

    An entry maps the folded value to (placeholder, how it must be written):
        _ANY_CASE        a complete value: an email, a number, an address, a full name
        _CAPITAL         a one-word name the detector found: it must start with a capital, so "will"
                         and "rose" in a sentence are left alone when the map holds "Will" or "Rose"
        _CAPITAL_INSIDE  one word of a longer name ("Stone" of "Mark Stone"), which no detector has
                         seen on its own: a capital counts only where an ordinary word would not
                         have one, so not at the start of the text or of a sentence
    Text that would point at two placeholders is skipped.
    """

    def __init__(self) -> None:
        self.entries: dict[str, tuple[str, int]] = {}
        self._clash: set[str] = set()
        self._by_first_word: dict[str, dict[tuple[int, int], set[str]]] = {}
        self._shapes: dict[str, list[tuple[int, int]]] = {}  # the same keys, longest value first
        self._seen = 0

    def _add(self, value: str, token: str, how: int) -> None:
        key = value.casefold()
        if len(value) < 3 or key in self._clash:
            return
        known = self.entries.get(key)
        if known is not None:
            if known[0] != token:
                self._clash.add(key)
                del self.entries[key]
            elif how < known[1]:
                self.entries[key] = (token, how)
            return
        first = _WORD.search(value)
        if first is None:
            return
        self.entries[key] = (token, how)
        word = first.group(0).casefold()
        shapes = self._by_first_word.setdefault(word, {})
        shape = (first.start(), len(value))
        if shape not in shapes:
            shapes[shape] = set()
            self._shapes[word] = sorted(shapes, key=lambda sh: -sh[1])
        shapes[shape].add(key)

    def update(self, mapping: dict[str, str]) -> None:
        """Take in the placeholders added to `mapping` since the last call (a map only ever grows)."""
        if self._seen == len(mapping):
            return
        for i, (token, value) in enumerate(mapping.items()):
            if i < self._seen:
                continue
            value = value.strip()
            if _tok.TOLERANT_RE.fullmatch(value):
                continue  # a literal token the customer typed, not a private value
            is_name = token.startswith("[NAME_")
            words = value.split()
            self._add(value, token, _CAPITAL if is_name and len(words) == 1 else _ANY_CASE)
            if is_name and len(words) > 1:
                for word in words:
                    word = word.strip(".,;:'\"()")
                    if len(word) >= 3 and word.isalpha() and word.casefold() not in _NAME_PARTICLES:
                        self._add(word, token, _CAPITAL_INSIDE)
        self._seen = len(mapping)

    @staticmethod
    def _starts_a_sentence(text: str, start: int) -> bool:
        i = start - 1
        while i >= 0 and text[i] in _OPENING:
            i -= 1
        if i < 0:
            return True
        if text[i] not in _SENTENCE_END:
            return False
        if text[i] == ".":  # "Mr. Stone", "Dr. Nair": the full stop belongs to a title
            j = i
            while j > 0 and text[j - 1].isalpha():
                j -= 1
            if text[j:i].casefold() in _TITLES:
                return False
        return True

    def mask(self, text: str) -> tuple[str, int]:
        """`text` with every known value replaced by its placeholder, and how many were replaced."""
        if not self.entries:
            return text, 0
        blocked = [m.span() for m in _tok.TOLERANT_RE.finditer(text)]  # never rewrite inside a placeholder
        b, n = 0, len(text)
        out: list[str] = []
        pos = hits = 0
        for m in _WORD.finditer(text):
            shapes = self._shapes.get(m.group(0).casefold())
            if shapes is None or m.start() < pos:
                continue
            while b < len(blocked) and blocked[b][1] <= m.start():
                b += 1
            keys_by_shape = self._by_first_word[m.group(0).casefold()]
            for offset, length in shapes:
                start = m.start() - offset
                end = start + length
                if start < pos or end > n or (b < len(blocked) and blocked[b][0] < end):
                    continue
                if b > 0 and blocked[b - 1][1] > start:
                    continue
                if start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
                    continue
                if end < n and (text[end].isalnum() or text[end] == "_"):
                    continue
                key = text[start:end].casefold()
                if key not in keys_by_shape[(offset, length)]:
                    continue
                entry = self.entries.get(key)
                if entry is None:
                    continue
                token, how = entry
                if how != _ANY_CASE and not text[start].isupper():
                    continue
                if how == _CAPITAL_INSIDE and self._starts_a_sentence(text, start):
                    continue
                out.append(text[pos:start])
                out.append(token)
                pos = end
                hits += 1
                break
        if not hits:
            return text, 0
        out.append(text[pos:])
        return "".join(out), hits


class Conversation:
    """Mask several texts that go to the LLM together, then store one placeholder map for all of them.

        conv = gw.conversation()
        masked = [conv.mask(t) for t in texts]     # [NAME_1] is the same person in every text
        request_id = conv.commit()                 # raises Held or EgressBlocked; nothing may be sent then
        ...
        gw.restore(request_id, reply)

    `Gateway.chat` and the HTTP server are built on this; use it directly for prompt shapes they do
    not cover (retrieved documents, several prompts in one batch). For chat messages and tool
    arguments use `privacy_gateway.messages.mask_message` with a conversation.

    A value that already has a placeholder in this conversation is masked wherever else it appears
    as a whole word, also where the detector missed it. So is each word of a multi-word name
    ("Priya" after "Priya Nair") when it is written with a capital inside a sentence. At the start
    of a sentence a capital proves nothing ("Mark this as urgent" after "Mark Stone"), so there the
    word is left to the detector. Set `remask_known = False` to turn the whole step off; a detail is
    then masked only where the detector itself finds it.

    Attributes: `hold_reasons` and `leftovers` (names collected so far), `count` (details masked so
    far, repeats included) and `counts` (the same, per entity type; "REPEAT" counts the repeats
    found by the rule above). Nothing is stored in the vault
    until `commit` succeeds. A conversation is used by one thread, for one request.
    """

    def __init__(self, gateway: Gateway, lang: str | None = None) -> None:
        self._gw = gateway
        self._lang = _check_lang(lang).value if lang is not None else None
        self._scope = _tok.Scope()
        self._masked: list[str] = []
        self._spent = 0.0  # seconds spent masking, for the event
        self._known = _KnownValues()
        self.remask_known = True  # set False to mask only what the detector finds in each text
        self.hold_reasons: list[str] = []
        self.leftovers: list[str] = []
        self.count = 0  # private details masked so far, repeats included
        self.counts: dict[str, int] = {}

    def mask(self, text: str, *, rules_only: bool = False) -> str:
        """Mask one text. `rules_only` is for instructions written by the developer (system prompts):
        IDs are still masked, but the name model is not run, because on instruction text it mistakes
        ordinary words for names and would rewrite the prompt."""
        _require_text(text)
        if not text:
            return text
        t0 = time.perf_counter()
        gw = self._gw
        language = gw._language(text, self._lang)
        spans, visible = gw._find(text, language.value, rules_only=rules_only)
        masked = self._apply(text, language, spans, visible)
        self._spent += time.perf_counter() - t0
        return masked

    def mask_many(
        self, texts: list[str], *, rules_only: bool = False, labels: list[str] | None = None, singles: int = 0
    ) -> list[str]:
        """Mask several short texts with one detector run and return them in the same order.

        For values that belong together and are each too short to be worth a run of their own: the
        string values of one tool-call arguments object. The name model costs about as much for
        three words as for a paragraph, so two thousand values masked one by one take minutes. The
        texts are joined with blank lines, detected once, and every detection is cut back to the
        text it lies in; a detection that reaches across two texts is masked in both.

        `labels` gives each text a short label (the JSON key it was stored under). The detector then
        reads "customer name: Rajesh Kumar", the way a form is written, and finds a bare name that
        it misses in a list of unrelated words. A label is never masked or returned; only the part
        of a detection that lies inside the text counts.

        `singles` is how many texts may get a detector run of their own on top: short texts (one to
        three words, no digits) in which the joint run found nothing, taken in order. A single word
        such as a surname is the case the joint run misses most often. It only applies when the name
        model runs; the rules read every text the same way alone or together.
        """
        for text in texts:
            _require_text(text)
        if labels is not None and len(labels) != len(texts):
            raise ValueError("labels must have one entry per text")
        prefixes = [_label_prefix(label) for label in labels] if labels is not None else [""] * len(texts)
        if len(texts) < 2 and not any(prefixes):
            return [self.mask(t, rules_only=rules_only) for t in texts]
        t0 = time.perf_counter()
        gw = self._gw
        joined = _JOIN.join(prefix + text for prefix, text in zip(prefixes, texts, strict=True))
        language = gw._language(joined, self._lang)
        spans, visible = gw._find(joined, language.value, rules_only=rules_only)
        spans = sorted(spans, key=lambda s: s.start)
        visible = sorted(visible)
        budget = 0 if rules_only or gw.system == "A" else max(0, singles)
        out: list[str] = []
        offset = i = 0
        for prefix, text in zip(prefixes, texts, strict=True):
            offset += len(prefix)
            end = offset + len(text)
            while i < len(spans) and spans[i].end <= offset:
                i += 1
            own: list[Span] = []
            j = i
            while j < len(spans) and spans[j].start < end:
                a, b = max(spans[j].start, offset), min(spans[j].end, end)
                if a < b:
                    piece = {"start": a - offset, "end": b - offset, "text": joined[a:b]}
                    own.append(spans[j].model_copy(update=piece))
                j += 1
            seen = [(max(a, offset) - offset, min(b, end) - offset) for a, b in visible if a < end and b > offset]
            if budget and not own and not seen and _SHORT_WORDS.fullmatch(text):
                budget -= 1
                own, seen = gw._find(text, language.value)
            out.append(self._apply(text, language, own, seen) if text else text)
            offset = end + len(_JOIN)
        self._spent += time.perf_counter() - t0
        return out

    def _apply(self, text: str, language: Lang, spans: list[Span], visible: list[tuple[int, int]]) -> str:
        """Write the placeholders for `spans` into `text`, mask known values, and note the hold decision."""
        gw = self._gw
        red = _tok.redact(text, spans, self._scope, blank=visible or None)
        masked, scan, extra = red.redacted_text, red.scan_text, 0
        if self.remask_known and self._scope.mapping:
            self._known.update(self._scope.mapping)
            masked, extra = self._known.mask(masked)
            if extra:
                scan = masked if red.scan_text == red.redacted_text else self._known.mask(scan)[0]
        hold = gw._decide(spans, scan, language)
        self.hold_reasons.extend(r.value for r in hold.reasons if r.value not in self.hold_reasons)
        self.leftovers.extend(k for k in hold.leftovers if k not in self.leftovers)
        self.count += len(spans) + extra
        for s in spans:
            self.counts[s.type.value] = self.counts.get(s.type.value, 0) + 1
        if extra:
            self.counts["REPEAT"] = self.counts.get("REPEAT", 0) + extra
        self._masked.append(masked)
        return masked

    def finds(self, text: str, *, rules_only: bool = True) -> bool:
        """Does a detector find a private detail in `text`? Nothing is masked or remembered.

        For values that must go out as written (identifiers): the caller refuses them on True.
        """
        _require_text(text)
        if not text:
            return False
        gw = self._gw
        spans, _ = gw._find(text, gw._language(text, self._lang).value, rules_only=rules_only)
        return bool(spans)

    def finds_id(self, text: str) -> bool:
        """Does the outgoing check see an ID in `text`? The same test as `Gateway.guard`, without the event.

        For ids the LLM issued (tool-call ids): the address and name rules are not asked.
        """
        _require_text(text)
        try:
            self._gw._guard_text(text)
        except EgressBlocked:
            return True
        return False

    def commit(self, *, allow_held: bool | Collection[str] = False, keep_held_map: bool = False) -> str:
        """Run the hold and outgoing checks, then store the placeholder map and return its request id.

        Raises `Held` when a text was held and `allow_held` does not cover every reason, and
        `EgressBlocked` when an ID is still visible. In both cases nothing may be sent, and the map
        is not stored: there is nothing to restore. `keep_held_map=True` stores it for a held
        conversation anyway, so a reviewer can look and restore; `Held.request_id` is then its id,
        and the caller must `forget` it. Without it `Held.request_id` is "".

        `allow_held` is True, False, or the hold reason names and leftover kinds you accept, for
        example `{"long_digit_run"}` (see `Gateway.chat`).
        """
        gw = self._gw
        duration = self._spent * 1000
        if self.hold_reasons and not _hold_allowed(allow_held, self.hold_reasons, self.leftovers):
            request_id = gw.vault.put(dict(self._scope.mapping)) if keep_held_map else ""
            gw._emit(
                "held",
                request_id,
                counts=dict(self.counts),
                hold_reasons=self.hold_reasons,
                leftovers=self.leftovers,
                duration_ms=duration,
            )
            raise Held(list(self.hold_reasons), list(self.leftovers), request_id)
        for text in self._masked:
            gw.guard(text)
        request_id = gw.vault.put(dict(self._scope.mapping))
        gw._emit(
            "redacted",
            request_id,
            counts=dict(self.counts),
            hold_reasons=self.hold_reasons,
            leftovers=self.leftovers,
            duration_ms=duration,
        )
        return request_id


class Gateway:
    """Masks text, checks it, and restores replies. One instance serves a whole process.

        gw = Gateway("rules")
        with Gateway("hybrid", vault_path="maps.db", vault_key=key) as gw: ...

    Arguments
        detector      "hybrid" (default; rules plus the name model, needs a model pack) or "rules".
        model_pack    path of the model pack to use; default is the installed, active pack.
                      One model is loaded per process, so this setting is process-wide.
        checker       True adds the second look by a local LLM at uncertain detections (hybrid only).
        vault         your own `VaultStore`. Not together with vault_path, vault_key or vault_ttl.
        vault_path    file of the persistent, encrypted SQLite vault. Needs vault_key.
        vault_key     64 hex characters or 32 bytes. Only with vault_path.
        preload       True loads the model now instead of on the first request.
        policy        a `Policy`: which types to mask, values to leave visible, values and detectors
                      to add. None masks everything the detector finds.
        hold_profile  "letters" (default, the evaluated behaviour) or "chat", which holds fewer
                      short prompts for dates and order numbers (see docs/component/chat-profile.md).
        default_lang  the language used when a call gives none; None guesses it from the text.
        vault_ttl     seconds a placeholder map is kept by the built-in vault (default 24 hours,
                      or PG_VAULT_TTL_SECONDS).
        on_event      called with each `Event`. It runs inside the call, so keep it quick; an
                      exception it raises is logged by type and does not stop the gateway.

    Without vault arguments the vault is in memory, or the SQLite vault when PG_VAULT_PATH and
    PG_VAULT_KEY (or PG_VAULT_KEY_FILE) are set; the older names VAULT_PATH and VAULT_KEY still work. The methods are safe to call from several threads; a `Conversation` is not
    shared between threads.
    """

    def __init__(
        self,
        detector: str = "hybrid",
        *,
        model_pack: str | Path | None = None,
        checker: bool = False,
        vault: VaultStore | None = None,
        vault_path: str | Path | None = None,
        vault_key: str | bytes | None = None,
        preload: bool = False,
        policy: Policy | None = None,
        hold_profile: str = "letters",
        default_lang: str | None = None,
        vault_ttl: int | None = None,
        on_event: Callable[[Event], None] | None = None,
    ) -> None:
        if detector not in _SYSTEMS:
            raise ValueError(f"detector must be 'hybrid' or 'rules', not {detector!r}")
        if checker and detector != "hybrid":
            raise ValueError("the checker LLM only applies to the hybrid detector")
        if hold_profile not in _PROFILES:
            raise ValueError("hold_profile must be 'letters' or 'chat'")
        if policy is not None and not isinstance(policy, Policy):
            raise TypeError("policy must be a privacy_gateway.Policy")
        if on_event is not None and not callable(on_event):
            raise TypeError("on_event must be callable")
        if vault_key is not None and vault_path is None:
            raise ValueError("vault_key only applies with vault_path; without a path the vault is in memory")
        if vault_path is not None and vault_key is None:
            raise ValueError("vault_path needs vault_key (64 hex characters or 32 bytes)")
        if vault is not None and (vault_path is not None or vault_ttl is not None):
            raise ValueError("pass either your own vault, or vault_path / vault_key / vault_ttl for the built-in one")
        if vault is not None and not isinstance(vault, VaultStore):
            raise TypeError("vault must have put, get and delete (see privacy_gateway.VaultStore)")
        if vault_ttl is not None and (isinstance(vault_ttl, bool) or not isinstance(vault_ttl, int) or vault_ttl < 1):
            raise ValueError("vault_ttl must be a whole number of seconds, 1 or more")

        self.detector = detector
        self.system = "D" if checker else _SYSTEMS[detector]
        self.policy = policy
        self.hold_profile = hold_profile
        self.default_lang = _check_lang(default_lang).value if default_lang is not None else None
        self._on_event = on_event
        if detector == "hybrid":
            previous = _model.pack_override()
            if model_pack is not None:
                _model.use_pack(model_pack)  # process-wide: one model is loaded per process
            try:
                _model.resolve_backend()  # raises ModelUnavailable now, not on the first request
            except _model.ModelUnavailable:
                # a pack that cannot be used must not stay the choice of every later Gateway
                _model.restore_pack_override(previous)
                raise
            if preload:
                _model.get_model()

        self.vault: VaultStore
        if vault is not None:
            self.vault = vault
        elif vault_path is not None and vault_key is not None:
            key = _key_from_hex(vault_key) if isinstance(vault_key, str) else vault_key
            self.vault = SqliteVault(vault_path, key, ttl=vault_ttl)
        else:
            # PG_VAULT_PATH with PG_VAULT_KEY or PG_VAULT_KEY_FILE (older names VAULT_PATH, VAULT_KEY)
            # from the environment, else in memory
            self.vault = open_vault(ttl=vault_ttl)

    # ---------------------------------------------------------------- lifecycle
    def close(self) -> None:
        """Release the vault (closes the SQLite file). The in-memory vault needs no closing."""
        close = getattr(self.vault, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> Gateway:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    # ---------------------------------------------------------------- the three steps
    def redact(self, text: str, *, lang: str | None = None, request_id: str | None = None) -> Redacted:
        """Mask one text. `lang` is en, hi, hi-Latn, de, fr or es; guessed when left out.

        A held text is returned, not refused, and its placeholder map is kept: a reviewer needs both
        to look at it and to restore it. So check before sending. Either call `gw.guard(result)`,
        which raises `Held` for a held text, or `result.raise_if_held()`. `forget` the request id
        when the text will not be used.
        """
        t0 = time.perf_counter()
        _require_text(text)
        language = self._language(text, lang)
        spans, visible = self._find(text, language.value)
        spans = sorted(spans, key=lambda s: s.start)
        red = _tok.redact(text, spans, blank=visible or None)
        hold = self._decide(spans, red.scan_text, language)
        rid = self.vault.put(red.mapping, request_id)
        reasons = [r.value for r in hold.reasons]
        duration = round((time.perf_counter() - t0) * 1000, 3)
        self._emit(
            "held" if hold.held else "redacted",
            rid,
            counts=dict(Counter(s.type.value for s in spans)),
            hold_reasons=reasons,
            leftovers=hold.leftovers,
            duration_ms=duration,
        )
        return Redacted(
            text=red.redacted_text,
            request_id=rid,
            spans=spans,
            placeholders=red.span_tokens,
            held=hold.held,
            hold_reasons=reasons,
            leftovers=hold.leftovers,
            lang=language.value,
            duration_ms=duration,
        )

    def guard(self, text: str | Redacted, *, allow_held: bool | Collection[str] = False) -> None:
        """Last check before text leaves. Raises, or returns None when the text may go.

        Give it the `Redacted` result: a held text then raises `Held` (unless `allow_held` covers its
        reasons), and its text is checked for visible IDs. Given a plain str it can only do the
        second part: it raises `EgressBlocked` if the rules still see an ID. With a policy, the ID
        types and the allowed values the policy left visible are not counted.
        """
        if isinstance(text, Redacted):
            if text.held and not _hold_allowed(allow_held, text.hold_reasons, text.leftovers):
                raise Held(list(text.hold_reasons), list(text.leftovers), text.request_id)
            text = text.text
        _require_text(text, "guard() takes a str or a Redacted; text")
        t0 = time.perf_counter()
        try:
            self._guard_text(text)
        except EgressBlocked as e:
            self._emit("blocked", counts={t: 1 for t in e.types}, duration_ms=(time.perf_counter() - t0) * 1000)
            raise

    def restore(self, request_id: str, text: str, *, strict: bool = False) -> Restored:
        """Put the real values back into text that carries this request's placeholders.

        Check `complete` on the result before using the text where a stray placeholder matters.
        `strict=True` raises `RestoreIncomplete` instead of returning an incomplete result.
        Raises `UnknownRequest` when the map is gone.
        """
        t0 = time.perf_counter()
        _require_text(text)
        mapping = self._mapping(request_id)
        r = _tok.restore(text, mapping)
        result = Restored(r.restored_text, r.restored, r.unrestored, r.invented, r.ambiguous, r.leftover)
        self._emit_restored(request_id, [r], t0)
        if strict and not result.complete:
            raise RestoreIncomplete(result.invented, result.ambiguous, result.leftover)
        return result

    def restore_json(self, request_id: str, raw: str) -> str:
        """Restore inside JSON held in a string, such as the tool-call arguments in an LLM reply.

        String values and keys are restored and the result is serialised again, so it stays valid
        JSON when a real value contains a quote, a backslash or a line break. Text that is not valid
        JSON is restored as plain text. A number that was masked comes back as a string.
        """
        t0 = time.perf_counter()
        _require_text(raw, "raw")
        mapping = self._mapping(request_id)
        results: list[_tok.Restoration] = []

        def one(value: str) -> str:
            results.append(_tok.restore(value, mapping))
            return results[-1].restored_text

        out = restore_json_with(raw, one)
        self._emit_restored(request_id, results, t0)
        return out

    def forget(self, request_id: str) -> None:
        """Delete this request's placeholder map now, without waiting for it to expire."""
        _require_text(request_id, "request_id")
        self.vault.delete(request_id)
        self._emit("forgotten", request_id)

    def conversation(self, *, lang: str | None = None, remask_known: bool = True) -> Conversation:
        """Several texts that travel together and share one placeholder numbering (see Conversation).

        `remask_known=False` masks a detail only where the detector finds it, not wherever a value
        that already has a placeholder appears again.
        """
        conv = Conversation(self, lang)
        conv.remask_known = bool(remask_known)
        return conv

    # ---------------------------------------------------------------- all three around one LLM call
    def chat(
        self,
        messages: list[Message],
        llm: LLM,
        *,
        lang: str | None = None,
        allow_held: bool | Collection[str] = False,
        system_messages: str = "rules",
        keep_map: bool = False,
        remask_known: bool = True,
    ) -> ChatReply:
        """Mask every message, check them, call `llm` with the masked messages, restore its reply.

        One numbering is shared by the whole conversation, so [NAME_1] is the same person in every
        message. `llm` is an OpenAICompatible or any callable taking the messages and returning text.

        Each outgoing message is rebuilt from the fields that can be checked: content, tool-call
        arguments, names and ids (see `privacy_gateway.messages`). Images, audio, files and unknown
        fields cannot be checked, so the request is refused with `UnsupportedMessage`, a TypeError.
        After masking, the complete payload is checked once more for visible IDs.

        `system_messages="rules"` (default): messages with role "system" or "developer" are your own
        instructions, so only IDs are masked in them. Pass "full" if you put customer text there.

        `allow_held`: False (default) raises `Held` for a held conversation and sends nothing. True
        sends it anyway. A set of hold reason names and leftover kinds, such as `{"long_digit_run"}`,
        sends it only when every reason is in the set.

        The placeholder map is deleted as soon as the reply is restored, and also when the request is
        held or blocked or the LLM fails. `keep_map=True` keeps it after a successful call, for
        restoring later texts with `reply.request_id`; you then `forget` it yourself.

        `remask_known` (default True): a value that got a placeholder in one message is masked in
        every other message too, also where the detector missed it, and so is one word of a longer
        name when it is written with a capital inside a sentence. This can replace an ordinary
        capitalised word that is also part of a masked name ("the Stone bridge" after "Mark Stone").
        Pass False to mask only what the detector finds in each message.
        """
        if system_messages not in ("rules", "full"):
            raise ValueError("system_messages must be 'rules' or 'full'")
        if not isinstance(messages, list):
            raise TypeError(f"messages must be a list of message dicts, not {type(messages).__name__}")
        if not messages:
            raise ValueError("messages must not be empty")
        if not all(isinstance(m, dict) for m in messages):
            raise TypeError("messages must be a list of message dicts")
        if not callable(llm):
            raise TypeError("llm must be callable: an OpenAICompatible or a function taking the messages")

        conv = self.conversation(lang=lang, remask_known=remask_known)
        sent: list[Message] = [mask_message(conv, m, system_messages=system_messages) for m in messages]
        request_id = conv.commit(allow_held=allow_held)
        try:
            guard_payload(self, sent)  # the whole payload, including the fields masking did not rewrite
            raw = llm(sent)
        except BaseException:
            self.forget(request_id)  # nothing will be restored: do not leave the real values behind
            raise
        if not isinstance(raw, str):
            self.forget(request_id)
            raise LlmError("the LLM callable returned no text (a str is expected)")
        try:
            restored = self.restore(request_id, raw)
        finally:
            if not keep_map:
                self.forget(request_id)
        return ChatReply(text=restored.text, request_id=request_id, sent=sent, raw_reply=raw, restored=restored)

    # ---------------------------------------------------------------- internals
    def _language(self, text: str, lang: str | None) -> Lang:
        if lang is not None:
            return _check_lang(lang)
        if self.default_lang is not None:
            return Lang(self.default_lang)
        if self.hold_profile == "chat":
            return Lang(guess_lang_chat(text))  # short prompts: a few words must not pick the language
        return Lang(guess_lang(text))

    def _find(self, text: str, lang: str, *, rules_only: bool = False) -> tuple[list[Span], list[tuple[int, int]]]:
        """Detect, then apply the policy. Returns the spans to mask and the ranges policy left visible."""
        system = "A" if rules_only else self.system
        if self.hold_profile == "letters":
            spans, _ = detect(text, system, lang)
        else:
            spans, _ = detect(text, system, lang, profile=self.hold_profile)
        if self.policy is None:
            return spans, []
        return self.policy.apply(text, spans, lang)

    def _decide(self, spans: list[Span], scan_text: str, language: Lang) -> Any:
        if self.hold_profile == "letters":
            return decide(spans, scan_text, language)
        return decide(spans, scan_text, language, profile=self.hold_profile)

    def _guard_text(self, text: str) -> None:
        policy = self.policy
        if policy is None:
            egress_guard(text)
            return
        # The same check, minus what the policy chose to leave visible: types it does not mask and
        # values on its allow list. Everything else still blocks.
        hits = sorted(
            {
                s.type
                for s in _rules.detect_ids(text)
                if s.type in GUARD_TYPES and policy.masks(s.type) and not policy.allows(text[s.start : s.end])
            }
        )
        if hits:
            raise EgressBlocked(hits)

    def _mapping(self, request_id: str) -> dict[str, str]:
        _require_text(request_id, "request_id")
        mapping = self.vault.get(request_id)
        if mapping is None:
            raise UnknownRequest(request_id)
        return mapping

    def _emit_restored(self, request_id: str, results: list[_tok.Restoration], t0: float) -> None:
        counts = {
            name: len({p for r in results for p in getattr(r, name)})
            for name in ("restored", "invented", "ambiguous", "leftover")
        }
        self._emit("restored", request_id, counts=counts, duration_ms=(time.perf_counter() - t0) * 1000)

    def _emit(
        self,
        kind: str,
        request_id: str = "",
        *,
        counts: dict[str, int] | None = None,
        hold_reasons: Collection[str] = (),
        leftovers: Collection[str] = (),
        duration_ms: float = 0.0,
    ) -> None:
        """Tell the log and the callback what happened. Only names, counts and timings go in."""
        event = Event(kind, request_id, counts or {}, tuple(hold_reasons), tuple(leftovers), round(duration_ms, 3))
        if _log.isEnabledFor(logging.INFO):
            _log.info(
                "%s request_id=%s counts=%s hold_reasons=%s leftovers=%s duration_ms=%.1f",
                event.kind,
                _safe_id(event.request_id),
                ",".join(f"{k}:{v}" for k, v in sorted(event.counts.items())) or "-",
                ",".join(event.hold_reasons) or "-",
                ",".join(event.leftovers) or "-",
                event.duration_ms,
            )
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception as e:  # a broken metrics hook must not decide whether text is masked
                _log.warning("on_event raised %s; the event was dropped", type(e).__name__)


_PLAIN_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


def _safe_id(request_id: str) -> str:
    """Request ids are normally UUIDs. A caller-chosen id that is not a plain token is not written to the log."""
    if not request_id:
        return "-"
    return request_id if _PLAIN_ID.fullmatch(request_id) else "(not shown)"
