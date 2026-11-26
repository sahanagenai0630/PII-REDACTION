"""Hold logic: decide whether a redacted letter waits for a human instead of going to the LLM.

CLAUDE.md section 4 (hold logic) and hard rule 5 (fail closed). A letter is held when:

- uncertain_band: a model span scored inside the uncertain band (low <= score < high);
- leftover_scan: the *redacted* text still contains something risky outside the placeholders:
  a PAN shape, 12 digits that fail Verhoeff, card-length digits that fail Luhn, any run of 8 or more
  digits, an email- or UPI-like string, or a capitalised word right after a title (Mr, Shri, Herr ...);
- hinglish_low_confidence: a Hinglish (or mixed-script) letter whose names were found with low
  confidence, or where no name was found at all;
- unvalidated_shape_no_cue: 12 Aadhaar-like digits that fail Verhoeff, or card-length digits that
  fail Luhn, with no cue word nearby. The rules leave these unmasked (they are usually order or
  transaction numbers), so a human decides.

Holding never changes the automatic recall numbers: the masking has already happened. Holding only
decides whether the masked letter may leave the network without a human look. Results report the
held share and the leak rate after review separately (CLAUDE.md 9, review layer).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from contracts.api import HoldReason
from contracts.span import Lang, Source, Span
from idformats import india
from pipeline.tokenise import TOLERANT_RE

HOLD_LOW = float(os.environ.get("HOLD_LOW", "0.50"))
HOLD_HIGH = float(os.environ.get("HOLD_HIGH", "0.85"))
HINGLISH_NAME_MIN = float(os.environ.get("HINGLISH_NAME_MIN", "0.85"))

_PAN_SHAPE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z0-9])")
_DIGIT_RUN = re.compile(r"(?<!\d)\d(?:[ -]?\d){7,}(?!\d)")
_EMAIL_LIKE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*")
_TITLE_NAME = re.compile(
    r"(?<![A-Za-z])(?:Mr|Mrs|Ms|Dr|Shri|Smt|Sri|Kumari|Herr|Frau|Mme|Sra?|Don|Doña)\.?\s+[A-ZÀ-Ý][a-zà-ÿ]+"
)


@dataclass(frozen=True)
class HoldDecision:
    held: bool
    reasons: list[HoldReason]
    leftovers: list[str]  # kinds found by the leftover scan (never the values)


def _blank_placeholders(text: str) -> str:
    """Replace every placeholder with spaces of the same length, so the scan only sees unmasked text."""
    return TOLERANT_RE.sub(lambda m: " " * len(m.group(0)), text)


def leftover_scan(redacted_text: str) -> list[str]:
    """Kinds of risky strings still visible in the redacted text (for the hold reason and the UI)."""
    text = _blank_placeholders(redacted_text)
    kinds: set[str] = set()
    if _PAN_SHAPE.search(text):
        kinds.add("pan_shape")
    for m in _DIGIT_RUN.finditer(text):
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


def decide(spans: list[Span], redacted_text: str, lang: Lang) -> HoldDecision:
    reasons: list[HoldReason] = []
    if any(s.source == Source.MODEL and HOLD_LOW <= (s.score or 0.0) < HOLD_HIGH for s in spans):
        reasons.append(HoldReason.UNCERTAIN_BAND)
    leftovers = leftover_scan(redacted_text)
    shape_only = {"aadhaar_shape_checksum_failed", "card_shape_checksum_failed"}
    if set(leftovers) - shape_only:
        reasons.append(HoldReason.LEFTOVER_SCAN)
    if lang == Lang.HI_LATN:
        names = [s for s in spans if s.type.value == "NAME"]
        if not names or min(s.score or 0.0 for s in names) < HINGLISH_NAME_MIN:
            reasons.append(HoldReason.HINGLISH_LOW_CONFIDENCE)
    if set(leftovers) & shape_only:
        reasons.append(HoldReason.UNVALIDATED_SHAPE_NO_CUE)
    return HoldDecision(held=bool(reasons), reasons=reasons, leftovers=leftovers)
