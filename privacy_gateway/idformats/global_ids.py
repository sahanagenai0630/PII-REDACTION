"""US and UK identifier formats for the MVP: generators and validators in one module.

Same convention as india.py and eu.py: making a valid ID and checking one share this code.
Generated values are synthetic only. Phone numbers come from the ranges reserved for fiction
(US 555-0100..0199, UK Ofcom drama ranges), so a generated number can never ring a real person.

SSN (US Social Security number)
    AAA-GG-SSSS. Area not 000, 666 or 900-999; group not 00; serial not 0000. No check digit,
    so the rules want the dashed shape or a cue word ("SSN", "social security").
ROUTING_NO (US ABA routing transit number)
    9 digits, prefix 00-12, 21-32, 61-72 or 80; checksum 3*(d1+d4+d7) + 7*(d2+d5+d8) + (d3+d6+d9) = 0 mod 10.
UK_NINO (UK National Insurance number)
    Two letters, six digits, one suffix letter A-D: "QQ 12 34 56 C". First letter not D F I Q U V;
    second letter not D F I Q U V O; prefixes BG GB KN NK NT TN ZZ are never issued.
SORT_CODE (UK bank sort code)
    NN-NN-NN, recognised next to a cue ("sort code"); no public check.
PHONE_INTL
    US/Canada +1 NXX NXX XXXX (N = 2-9) and UK +44 / 0 numbers.
"""

from __future__ import annotations

import random
import re

_NINO_BAD_FIRST = set("DFIQUV")
_NINO_BAD_SECOND = set("DFIQUVO")
_NINO_BAD_PREFIX = {"BG", "GB", "KN", "NK", "NT", "TN", "ZZ"}
_ROUTING_PREFIXES = [*range(0, 13), *range(21, 33), *range(61, 73), 80]


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.SystemRandom()


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


# ------------------------------------------------------------------ SSN
def validate_ssn(value: str) -> bool:
    d = _digits(value)
    if len(d) != 9:
        return False
    area, group, serial = int(d[:3]), int(d[3:5]), int(d[5:])
    return area not in (0, 666) and area < 900 and group != 0 and serial != 0


def generate_ssn(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    while True:
        area = r.randint(1, 899)
        if area != 666:
            break
    return f"{area:03d}-{r.randint(1, 99):02d}-{r.randint(1, 9999):04d}"


# ------------------------------------------------------------------ ABA routing number
def routing_checksum_ok(d: str) -> bool:
    n = [int(c) for c in d]
    return (3 * (n[0] + n[3] + n[6]) + 7 * (n[1] + n[4] + n[7]) + (n[2] + n[5] + n[8])) % 10 == 0


def validate_routing(value: str) -> bool:
    d = _digits(value)
    return len(d) == 9 and int(d[:2]) in _ROUTING_PREFIXES and routing_checksum_ok(d)


def generate_routing(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    head = f"{r.choice(_ROUTING_PREFIXES):02d}" + "".join(str(r.randint(0, 9)) for _ in range(6))
    for last in range(10):
        if routing_checksum_ok(head + str(last)):
            return head + str(last)
    raise AssertionError("a routing check digit always exists")


# ------------------------------------------------------------------ UK National Insurance number
def validate_nino(value: str) -> bool:
    v = re.sub(r"\s", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{6}[A-D]", v):
        return False
    return v[0] not in _NINO_BAD_FIRST and v[1] not in _NINO_BAD_SECOND and v[:2] not in _NINO_BAD_PREFIX


def generate_nino(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    letters = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    while True:
        a, b = r.choice(letters), r.choice(letters)
        if a not in _NINO_BAD_FIRST and b not in _NINO_BAD_SECOND and a + b not in _NINO_BAD_PREFIX:
            break
    num = "".join(str(r.randint(0, 9)) for _ in range(6))
    return f"{a}{b} {num[:2]} {num[2:4]} {num[4:]} {r.choice('ABCD')}"


# ------------------------------------------------------------------ UK sort code
def validate_sort_code(value: str) -> bool:
    return re.fullmatch(r"\d{2}[- ]?\d{2}[- ]?\d{2}", value.strip()) is not None


def generate_sort_code(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    return "-".join(f"{r.randint(0, 99):02d}" for _ in range(3))


# ------------------------------------------------------------------ phones (fiction ranges)
def validate_phone_intl(value: str) -> bool:
    d = _digits(value)
    if value.strip().startswith("+1") or (len(d) == 11 and d[0] == "1"):
        d = d[1:]
        return len(d) == 10 and d[0] in "23456789" and d[3] in "23456789"
    if value.strip().startswith("+44"):
        return 9 <= len(d) - 2 <= 10
    if len(d) == 10:  # US national format
        return d[0] in "23456789" and d[3] in "23456789"
    if d.startswith("0") and len(d) == 11:  # UK national format
        return True
    return False


def generate_phone_us(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    area = r.choice(["212", "312", "415", "646", "702", "512", "206", "617"])
    form = r.choice(["({a}) 555-01{x:02d}", "{a}-555-01{x:02d}", "+1 {a} 555 01{x:02d}", "{a}.555.01{x:02d}"])
    return form.format(a=area, x=r.randint(0, 99))


def generate_phone_uk(rng: random.Random | None = None) -> str:
    r = _rng(rng)
    if r.random() < 0.5:
        return r.choice(["07700 900{x:03d}", "+44 7700 900{x:03d}"]).format(x=r.randint(0, 999))
    return r.choice(["020 7946 0{x:03d}", "+44 20 7946 0{x:03d}"]).format(x=r.randint(0, 999))
