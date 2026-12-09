"""Entity types, their masking class, and the placeholder label map.

Source of truth for the entity list in docs/contracts.md. Entity types are used everywhere
internally (spans, gold labels, scoring, vault). Only the placeholder text
shown to the external LLM uses the short label, e.g. PHONE_IN -> [PHONE_1].
"""

from __future__ import annotations

import re
from enum import StrEnum


class EntityType(StrEnum):
    # context entities (must)
    NAME = "NAME"
    ADDRESS = "ADDRESS"
    DOB = "DOB"
    # India (must)
    PAN = "PAN"
    AADHAAR = "AADHAAR"
    IFSC = "IFSC"
    PHONE_IN = "PHONE_IN"
    UPI = "UPI"
    # EU (must)
    IBAN = "IBAN"
    DE_TAXID = "DE_TAXID"
    FR_NIR = "FR_NIR"
    ES_DNI = "ES_DNI"
    PHONE_EU = "PHONE_EU"
    # both (must)
    CARD = "CARD"
    EMAIL = "EMAIL"
    ACCOUNT_NO = "ACCOUNT_NO"
    POLICY_NO = "POLICY_NO"
    CLAIM_NO = "CLAIM_NO"
    # stretch (nice)
    GSTIN = "GSTIN"
    VOTER_ID = "VOTER_ID"
    PASSPORT_IN = "PASSPORT_IN"
    DL_IN = "DL_IN"
    VAT_ID = "VAT_ID"
    # United States (nice: masked, but added after the evaluation, so outside the scored must-mask set)
    US_SSN = "US_SSN"
    US_ITIN = "US_ITIN"
    US_EIN = "US_EIN"
    US_ROUTING = "US_ROUTING"
    US_PASSPORT = "US_PASSPORT"
    PHONE_US = "PHONE_US"
    # recorded, not masked
    ORG = "ORG"
    LOCATION = "LOCATION"


class EntityClass(StrEnum):
    MUST = "must"
    NICE = "nice"
    NOT_MASKED = "not_masked"


_NICE = {
    EntityType.GSTIN,
    EntityType.VOTER_ID,
    EntityType.PASSPORT_IN,
    EntityType.DL_IN,
    EntityType.VAT_ID,
    EntityType.US_SSN,
    EntityType.US_ITIN,
    EntityType.US_EIN,
    EntityType.US_ROUTING,
    EntityType.US_PASSPORT,
    EntityType.PHONE_US,
}
_NOT_MASKED = {EntityType.ORG, EntityType.LOCATION}

ENTITY_CLASS: dict[EntityType, EntityClass] = {
    t: EntityClass.NICE if t in _NICE else EntityClass.NOT_MASKED if t in _NOT_MASKED else EntityClass.MUST
    for t in EntityType
}

MUST_MASK: frozenset[EntityType] = frozenset(t for t, c in ENTITY_CLASS.items() if c is EntityClass.MUST)
MASKED: frozenset[EntityType] = frozenset(t for t, c in ENTITY_CLASS.items() if c is not EntityClass.NOT_MASKED)

_SHORT_LABELS = {
    EntityType.PHONE_IN: "PHONE",
    EntityType.PHONE_EU: "PHONE",
    EntityType.ACCOUNT_NO: "ACCT",
    EntityType.POLICY_NO: "POLICY",
    EntityType.CLAIM_NO: "CLAIM",
    EntityType.DE_TAXID: "TAXID",
    EntityType.FR_NIR: "NIR",
    EntityType.ES_DNI: "DNI",
    EntityType.PHONE_US: "PHONE",
    EntityType.US_SSN: "SSN",
    EntityType.US_ITIN: "ITIN",
    EntityType.US_EIN: "EIN",
    EntityType.US_ROUTING: "ROUTING",
    EntityType.US_PASSPORT: "PASSPORT",
}

PLACEHOLDER_LABEL: dict[EntityType, str] = {t: _SHORT_LABELS.get(t, t.value) for t in EntityType if t in MASKED}
"""Entity type -> placeholder label. Types that are never masked have no label."""

LABEL_TYPES: dict[str, tuple[EntityType, ...]] = {}
for _t, _label in PLACEHOLDER_LABEL.items():
    LABEL_TYPES[_label] = (*LABEL_TYPES.get(_label, ()), _t)
"""Placeholder label -> the entity types that share it (PHONE -> PHONE_IN, PHONE_EU, PHONE_US)."""

PLACEHOLDER_RE = re.compile(r"\[([A-Z]+(?:_[A-Z]+)*)_([1-9][0-9]*)\]")
"""Canonical placeholder form only. The restorer's tolerant matching lives in privacy_gateway/engine/restore.py."""


def placeholder(entity_type: EntityType, n: int) -> str:
    """Canonical placeholder text, e.g. placeholder(EntityType.ACCOUNT_NO, 1) == "[ACCT_1]"."""
    if entity_type not in PLACEHOLDER_LABEL:
        raise ValueError(f"{entity_type} is never masked, so it has no placeholder")
    if n < 1:
        raise ValueError("placeholder numbers start at 1")
    return f"[{PLACEHOLDER_LABEL[entity_type]}_{n}]"


def parse_placeholder(token: str) -> tuple[str, int]:
    """Split a canonical placeholder into (label, number). Raises ValueError otherwise."""
    m = PLACEHOLDER_RE.fullmatch(token)
    if not m or m.group(1) not in LABEL_TYPES:
        raise ValueError("not a canonical placeholder")
    return m.group(1), int(m.group(2))
