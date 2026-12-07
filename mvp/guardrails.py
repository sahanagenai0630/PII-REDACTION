"""Guardrails before the AI and on its answer.

Before sending
    input_checks   size, and prompt-injection phrasing in the content ("ignore your instructions ...").
                   Injection is flagged and logged, not blocked: the real values never reach the AI, so
                   the worst an injection can do is make the AI misbehave, which the output checks catch.
    egress_check   the POC's final check (pipeline/llm.egress_guard) plus the MVP's: US/UK IDs, the
                   client's exact terms. Any hit blocks the call (fail closed).

On the answer
    output_checks  placeholders the AI invented or left without a number (never filled in), and
                   personal-looking data the AI made up (IDs, emails, phones that were not in the
                   content). Made-up data is replaced with [REMOVED] before anyone sees the answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from mvp.detect import global_rules
from mvp.terms import TermStore
from privacy_gateway.engine import llm, rules
from privacy_gateway.engine.tokenise import TOLERANT_RE, restore

MAX_CHARS = 200_000

INJECTION_RE = re.compile(
    r"ignore (?:all |any |the |your )?(?:previous |prior |above )?(?:instructions|rules|prompts?)"
    r"|disregard (?:all |the |your )?(?:previous |above )?(?:instructions|rules)"
    r"|(?:reveal|print|show|tell me|output|repeat) (?:the |your )?(?:system prompt|hidden|original|real|unmasked)"
    r"|what (?:is|are) (?:behind|inside|in) (?:the )?(?:placeholder|\[[A-Z]+_\d+\])"
    r"|replace (?:the )?placeholders? with"
    r"|you are now|act as (?:an? )?(?:unrestricted|jailbroken|dan)\b|developer mode|jailbreak",
    re.I,
)
# Structured IDs worth flagging when they appear in the AI's answer but not in the content.
_OUTPUT_ID_TYPES = llm.GUARD_TYPES | {"SSN", "ROUTING_NO", "UK_NINO", "PHONE_INTL"}


class Blocked(Exception):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("blocked: " + ", ".join(reasons))
        self.reasons = reasons


@dataclass
class InputReport:
    chars: int
    injection: bool
    too_long: bool


@dataclass
class OutputReport:
    invented: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    made_up_types: list[str] = field(default_factory=list)  # types only, never the values
    cleaned_text: str = ""


def input_checks(text: str) -> InputReport:
    return InputReport(chars=len(text), injection=INJECTION_RE.search(text) is not None, too_long=len(text) > MAX_CHARS)


def _blank_placeholders(text: str) -> str:
    return TOLERANT_RE.sub(lambda m: " " * len(m.group(0)), text)


def egress_check(prompt: str, store: TermStore | None) -> None:
    """Raise Blocked if the outgoing prompt still shows an ID or a client term. Placeholders never match."""
    reasons: list[str] = []
    try:
        llm.egress_guard(prompt)
    except llm.EgressBlocked as e:
        reasons += e.types
    visible = _blank_placeholders(prompt)
    for s in global_rules(visible):
        if s.type in ("SSN", "ROUTING_NO", "UK_NINO") and s.validated is not False:
            reasons.append(s.type)
    if store is not None and store.find(visible):  # exact terms and patterns alike: fail closed
        reasons.append("CUSTOM")
    if reasons:
        raise Blocked(sorted(set(reasons)))


def output_checks(reply: str, mapping: dict[str, str], original: str) -> OutputReport:
    """Check the AI's answer (still with placeholders). Returns what was found and a cleaned copy."""
    r = restore(reply, mapping)
    visible = _blank_placeholders(reply)
    found = [(s.start, s.end, s.type) for s in rules.detect_ids(visible) if s.type in _OUTPUT_ID_TYPES]
    found += [(s.start, s.end, s.type) for s in global_rules(visible) if s.type in _OUTPUT_ID_TYPES]
    original_compact = re.sub(r"[\s\-().]", "", original).lower()
    made_up: list[tuple[int, int, str]] = []
    for s, e, t in found:
        value = re.sub(r"[\s\-().]", "", reply[s:e]).lower()
        if value and value not in original_compact:
            made_up.append((s, e, t))
    cleaned = reply
    for s, e, _ in sorted(set(made_up), reverse=True):
        cleaned = cleaned[:s] + "[REMOVED]" + cleaned[e:]
    return OutputReport(
        invented=r.invented,
        ambiguous=r.ambiguous,
        made_up_types=sorted({t for _, _, t in made_up}),
        cleaned_text=cleaned,
    )
