"""Validators for United States identifiers. Added after the evaluation, so not in the scored dataset.

Same conventions as privacy_gateway/idformats/eu.py: `validate_<type>` runs the full check and ignores
spaces and hyphens inside the identifier. There are no generators here: nothing in the synthetic
dataset uses these types yet, and a random nine-digit number in the valid ranges can be a real
person's Social Security number.

Sources for the checks:
- US_SSN (Social Security number): nine digits AAA-GG-SSSS. Never issued: area 000, 666 and 900-999,
  group 00, serial 0000 (Social Security Administration; unchanged by the 2011 randomisation).
- US_ITIN (Individual Taxpayer Identification Number, IRS): nine digits starting with 9, with the
  fourth and fifth digits in 50-65, 70-88, 90-92 or 94-99. It never collides with a valid SSN.
- US_EIN (Employer Identification Number, IRS): nine digits written NN-NNNNNNN. There is no check
  digit, so the rules only mask it next to a cue word.
- US_ROUTING (ABA routing transit number): nine digits, 3(d1+d4+d7) + 7(d2+d5+d8) + (d3+d6+d9) is a
  multiple of 10, and the first two digits are 00-12, 21-32, 61-72 or 80.
- PHONE_US (North American Numbering Plan): optional +1, a three-digit area code and a three-digit
  exchange that both start with 2-9, then four digits.
- US_PASSPORT: nine digits, or one letter and eight digits (next-generation passports). No check
  digit in the number itself, so cue words only.
"""

from __future__ import annotations

import re

_SEPARATORS = re.compile(r"[\s\-]+")


def _digits(value: str) -> str:
    return _SEPARATORS.sub("", value)


def validate_ssn(value: str) -> bool:
    d = _digits(value)
    if len(d) != 9 or not d.isdigit():
        return False
    area, group, serial = d[:3], d[3:5], d[5:]
    return area not in ("000", "666") and area[0] != "9" and group != "00" and serial != "0000"


def validate_itin(value: str) -> bool:
    d = _digits(value)
    if len(d) != 9 or not d.isdigit() or d[0] != "9":
        return False
    g = int(d[3:5])
    return 50 <= g <= 65 or 70 <= g <= 88 or 90 <= g <= 92 or 94 <= g <= 99


def is_ein_shape(value: str) -> bool:
    return re.fullmatch(r"\d{2}-?\d{7}", value.strip()) is not None


def validate_routing(value: str) -> bool:
    d = _digits(value)
    if len(d) != 9 or not d.isdigit():
        return False
    prefix = int(d[:2])
    if not (prefix <= 12 or 21 <= prefix <= 32 or 61 <= prefix <= 72 or prefix == 80):
        return False
    n = [int(c) for c in d]
    return (3 * (n[0] + n[3] + n[6]) + 7 * (n[1] + n[4] + n[7]) + (n[2] + n[5] + n[8])) % 10 == 0


_PHONE = re.compile(r"(?:\+?1)?([2-9]\d{2})([2-9]\d{2})(\d{4})")


def validate_phone_us(value: str) -> bool:
    return _PHONE.fullmatch(re.sub(r"[\s().\-]", "", value)) is not None


def is_passport_shape(value: str) -> bool:
    return re.fullmatch(r"[A-Za-z]\d{8}|\d{9}", value.strip()) is not None
