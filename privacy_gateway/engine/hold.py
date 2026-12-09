"""Hold logic: decide whether a redacted letter waits for a human instead of going to the LLM.

This is the fail-closed step: when the gateway is not sure the masked text is clean, the text does
not leave. A letter is held when:

- uncertain_band: a model span scored inside the uncertain band (low <= score < high);
- leftover_scan: the *redacted* text still contains something risky outside the placeholders:
  a PAN shape, 12 digits that fail Verhoeff, card-length digits that fail Luhn, any run of 8 or more
  digits, an email- or UPI-like string, or a capitalised word right after a title (Mr, Shri, Herr ...);
- hinglish_low_confidence: a Hinglish letter where the model found a name with low confidence, or
  where no name was found at all (rule spans carry a fixed score, not a confidence, so they never
  count as low confidence);
- unvalidated_shape_no_cue: 12 Aadhaar-like digits that fail Verhoeff, or card-length digits that
  fail Luhn, with no cue word nearby. The rules leave these unmasked (they are usually order or
  transaction numbers), so a human decides.

Holding never changes the automatic recall numbers: the masking has already happened. Holding only
decides whether the masked letter may leave the network without a human look. Results report the
held share and the leak rate after review separately.

Profiles. "letters" is the default and the one that was evaluated: every rule above applies as written.
"chat" is opt-in, for short chat and agent prompts, where the letters profile holds every message that
merely mentions an ISO date or an order number. Under "chat" the leftover scan skips two kinds of digit run:
a valid ISO date or timestamp written with separators (2026-12-07, 2026-12-07 14:30:00) that has no
date-of-birth cue before it, and digits glued by a hyphen to one of a short list of prefixes that name
an order, an invoice, a ticket or a build (ORD-20260412, INV-2026-000184; the list is NEUTRAL_PREFIXES).
A run behind any other prefix (Acc-, DL-, MRN-, emp-) is held: the prefix may name a person's
identifier, and no list of such words would be complete. Everything else, including any bare run of
eight or more digits, is held exactly as under "letters". docs/component/chat-profile.md has the
measurements.
"""

from __future__ import annotations

import datetime
import os
import re
from dataclasses import dataclass

from privacy_gateway.contracts.api import HoldReason
from privacy_gateway.contracts.span import Lang, Source, Span
from privacy_gateway.engine import rules
from privacy_gateway.engine.tokenise import TOLERANT_RE
from privacy_gateway.idformats import india

PROFILES = ("letters", "chat")

HOLD_LOW = float(os.environ.get("HOLD_LOW", "0.50"))
HOLD_HIGH = float(
    os.environ.get("HOLD_HIGH", "0.70")
)  # dev review curve, 26 Nov: same leaks caught as 0.85, fewer holds
HINGLISH_NAME_MIN = float(os.environ.get("HINGLISH_NAME_MIN", "0.85"))

_PAN_SHAPE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")
_DIGIT_RUN = re.compile(r"(?<!\d)\d(?:[ -]?\d){7,}(?!\d)")
# One character on each side of the "@" is enough to say "an email- or UPI-like string is here". The earlier
# pattern ([A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*) finds a match in exactly the same texts, but
# re-read a long run of letters once for every start position (tests/unit/test_rules_equivalence.py).
_EMAIL_LIKE = re.compile(r"[A-Za-z0-9._%+-]@[A-Za-z0-9-]")
_TITLE_NAME = re.compile(
    r"(?<![A-Za-z])(?:Mr|Mrs|Ms|Dr|Shri|Smt|Sri|Kumari|Herr|Frau|Mme|Sra?|Don|Doña)\.?\s+[A-ZÀ-Ý][a-zà-ÿ]+"
)

# Chat profile only. An ISO date, optionally followed by a time, written with its separators.
_ISO_STAMP = re.compile(
    r"(?<![0-9])(\d{4})-(\d{2})-(\d{2})"
    r"(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,]\d{1,9})?)?(?:Z|[+-]\d{2}(?::?\d{2})?)?)?(?![0-9])"
)
# Chat profile only. Letters, then a hyphen, right before a digit run ("ORD-", "INV-").
_ALPHA_PREFIX = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,})-$")
# The only prefixes behind which a digit run is not held under "chat". Each names a thing, not a
# person: an order, an invoice, a ticket, a build. Any other prefix keeps the hold, because it may
# name an identifier ("Acc-", "DL-", "MRN-", "emp-") and a list of those could never be complete.
NEUTRAL_PREFIXES = frozenset("ord order inv invoice ref tkt ticket po rma sku job build bug issue task".split())


def check_profile(profile: str) -> str:
    """Return the profile name, or raise ValueError for one that does not exist (never guess a profile)."""
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}: use one of {', '.join(PROFILES)}")
    return profile


def _iso_spans(text: str) -> list[tuple[int, int]]:
    """Spans of valid ISO dates and timestamps with no date-of-birth cue before them."""
    out: list[tuple[int, int]] = []
    for m in _ISO_STAMP.finditer(text):
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            datetime.date(year, month, day)
        except ValueError:
            continue
        if m.group(4) is not None:
            if int(m.group(4)) > 23 or int(m.group(5)) > 59 or int(m.group(6) or 0) > 59:
                continue
        if rules.CUE_DOB.search(text[max(0, m.start() - 45) : m.start()]):
            continue  # "born 1988-04-03" is a date of birth, not a timestamp: keep the hold
        out.append(m.span())
    return out


def _has_neutral_prefix(text: str, start: int, run: str) -> bool:
    """True when the digit run at `start` has no spaces and follows one of NEUTRAL_PREFIXES and a hyphen."""
    if " " in run:
        return False
    m = _ALPHA_PREFIX.search(text[max(0, start - 33) : start])
    return m is not None and m.group(1).lower() in NEUTRAL_PREFIXES


@dataclass(frozen=True)
class HoldDecision:
    held: bool
    reasons: list[HoldReason]
    leftovers: list[str]  # kinds found by the leftover scan (never the values)


def _blank_placeholders(text: str) -> str:
    """Replace every placeholder with spaces of the same length, so the scan only sees unmasked text."""
    return TOLERANT_RE.sub(lambda m: " " * len(m.group(0)), text)


def leftover_scan(redacted_text: str, *, profile: str = "letters") -> list[str]:
    """Kinds of risky strings still visible in the redacted text (for the hold reason and the UI).

    `profile="chat"` skips ISO dates and timestamps and digit runs with a neutral letter prefix (see the
    module text); the default "letters" skips nothing.
    """
    chat = check_profile(profile) == "chat"
    text = _blank_placeholders(redacted_text)
    kinds: set[str] = set()
    if _PAN_SHAPE.search(text):
        kinds.add("pan_shape")
    iso = _iso_spans(text) if chat else []
    for m in _DIGIT_RUN.finditer(text):
        if chat and (
            any(a <= m.start() and m.end() <= b for a, b in iso) or _has_neutral_prefix(text, m.start(), m.group())
        ):
            continue
        digits = re.sub(r"\D", "", m.group())
        if len(digits) == 12 and not india.validate_verhoeff(digits):
            kinds.add("aadhaar_shape_checksum_failed")
        elif 13 <= len(digits) <= 19 and not india.validate_card(digits):
            kinds.add("card_shape_checksum_failed")
        else:
            kinds.add("long_digit_run")
    if _EMAIL_LIKE.search(text):
        kinds.add("email_or_upi_like")
    if _TITLE_NAME.search(text):
        kinds.add("title_then_capitalised_word")
    return sorted(kinds)


def decide(
    spans: list[Span],
    redacted_text: str,
    lang: Lang,
    *,
    low: float | None = None,
    high: float | None = None,
    profile: str = "letters",
) -> HoldDecision:
    """Hold or pass. `low`/`high` override the uncertain band (eval/review_curve.py tries several).

    `profile` only changes the leftover scan; the uncertain band and the Hinglish rule are the same in both.
    """
    check_profile(profile)
    band_low = HOLD_LOW if low is None else low
    band_high = HOLD_HIGH if high is None else high
    reasons: list[HoldReason] = []
    if any(s.source == Source.MODEL and band_low <= (s.score or 0.0) < band_high for s in spans):
        reasons.append(HoldReason.UNCERTAIN_BAND)
    leftovers = leftover_scan(redacted_text, profile=profile)
    shape_only = {"aadhaar_shape_checksum_failed", "card_shape_checksum_failed"}
    if set(leftovers) - shape_only:
        reasons.append(HoldReason.LEFTOVER_SCAN)
    if lang == Lang.HI_LATN:
        # Only a model score is a confidence; the rules give every cue-based name a fixed score.
        names = [s for s in spans if s.type.value == "NAME"]
        model_names = [s for s in names if s.source == Source.MODEL]
        if not names or any((s.score or 0.0) < HINGLISH_NAME_MIN for s in model_names):
            reasons.append(HoldReason.HINGLISH_LOW_CONFIDENCE)
    if set(leftovers) & shape_only:
        reasons.append(HoldReason.UNVALIDATED_SHAPE_NO_CUE)
    return HoldDecision(held=bool(reasons), reasons=reasons, leftovers=leftovers)
