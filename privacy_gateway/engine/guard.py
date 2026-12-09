"""The outgoing check: the last look at text that is about to leave for an LLM.

Masking can miss something. So before any call, the outgoing text is scanned again with the rules
detector, and if a structured ID (a card number, a national ID, an email address, a phone number) is
still visible, the call is blocked. Names and addresses are not checked here: they have no fixed
shape, so a rule cannot tell them from ordinary words. Placeholders are never matched by the rules.

This module is the whole of what the component needs from the old POC LLM adapter. It imports only
the rules, so it adds no dependency and makes no network call.
"""

from __future__ import annotations

from privacy_gateway.engine import rules
from privacy_gateway.errors import PrivacyGatewayError

__all__ = ["GUARD_TYPES", "EgressBlocked", "egress_guard"]

# Structured-ID types the egress guard blocks on (names/addresses are too fuzzy to block on).
GUARD_TYPES = {
    "PAN",
    "AADHAAR",
    "CARD",
    "IBAN",
    "EMAIL",
    "PHONE_IN",
    "PHONE_EU",
    "DE_TAXID",
    "FR_NIR",
    "ES_DNI",
    "UPI",
    "IFSC",
    "US_SSN",
    "US_ITIN",
    "US_EIN",
    "US_ROUTING",
    "US_PASSPORT",
    "PHONE_US",
}


class EgressBlocked(PrivacyGatewayError):
    """An ID is still visible in text that was about to be sent. Carries the ID types, never the values."""

    def __init__(self, types: list[str]):
        super().__init__("outgoing prompt still contains personal data: " + ", ".join(types))
        self.types = types


def egress_guard(prompt: str) -> None:
    """Block if the rules still see any structured ID in the outgoing prompt (hard rule 6).

    Shape-only matches (validated=False, e.g. a PAN whose holder-type letter is wrong) block too:
    a mistyped ID is still somebody's ID (hard rule 5). Placeholders are never matched by the rules.
    """
    hits = sorted({s.type for s in rules.detect_ids(prompt) if s.type in GUARD_TYPES})
    if hits:
        raise EgressBlocked(hits)
