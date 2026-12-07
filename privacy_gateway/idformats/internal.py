"""Invented bank and insurer reference formats (account, policy, claim).

These formats are made up for the POC; real banks and insurers use their own.
They are documented here so the generator and the rules detector agree.

ACCOUNT_NO
    full    : 9-18 digits, e.g. ``50100234567891`` (Indian style) — EU letters use IBANs instead
    partial : last 4 digits after a cue: "account ending 4521", "a/c XX4521", "A/c no. XXXX4521"

POLICY_NO
    ``POL-IN-2024-0081234``   (POL-<country>-<year>-<7 digits>)
    ``HLT/2023/004512``       (<LOB>/<year>/<6 digits>, LOB in HLT, MOT, LIF, HOM, TRV)
    ``VS-48213377-DE``        (VS-<8 digits>-<country>, EU style)

CLAIM_NO
    ``CLM-2025-004817``       (CLM-<year>-<6 digits>)
    ``CL2509001234``          (CL + 10 digits)
"""

from __future__ import annotations

import random
import re
import string

POLICY_LOBS = ("HLT", "MOT", "LIF", "HOM", "TRV")

POLICY_PATTERNS = (
    re.compile(r"POL-[A-Z]{2}-(?:19|20)[0-9]{2}-[0-9]{7}"),
    re.compile(r"(?:HLT|MOT|LIF|HOM|TRV)/(?:19|20)[0-9]{2}/[0-9]{6}"),
    re.compile(r"VS-[0-9]{8}-[A-Z]{2}"),
)
CLAIM_PATTERNS = (
    re.compile(r"CLM-(?:19|20)[0-9]{2}-[0-9]{6}"),
    re.compile(r"CL[0-9]{10}"),
)


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.SystemRandom()


def _d(source: random.Random, n: int) -> str:
    return "".join(source.choice(string.digits) for _ in range(n))


def generate_account_no(rng: random.Random | None = None) -> str:
    source = _rng(rng)
    return source.choice("123456789") + _d(source, source.randint(10, 15))


def generate_partial_account(rng: random.Random | None = None) -> str:
    """Just the visible tail; the generator writes the cue ("ending", "XX") around it."""
    return _d(_rng(rng), 4)


def generate_policy_no(rng: random.Random | None = None, *, country: str = "IN") -> str:
    source = _rng(rng)
    style = source.randrange(3)
    year = source.randint(2015, 2026)
    if style == 0:
        return f"POL-{country}-{year}-{_d(source, 7)}"
    if style == 1:
        return f"{source.choice(POLICY_LOBS)}/{year}/{_d(source, 6)}"
    return f"VS-{_d(source, 8)}-{country}"


def generate_claim_no(rng: random.Random | None = None) -> str:
    source = _rng(rng)
    if source.random() < 0.5:
        return f"CLM-{source.randint(2020, 2026)}-{_d(source, 6)}"
    return "CL" + _d(source, 10)


def is_policy_no(value: str) -> bool:
    return any(p.fullmatch(value) for p in POLICY_PATTERNS)


def is_claim_no(value: str) -> bool:
    return any(p.fullmatch(value) for p in CLAIM_PATTERNS)
