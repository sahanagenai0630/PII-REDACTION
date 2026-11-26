"""Generators and validators for EU identifiers used in the synthetic letters.

All generated values are synthetic. They have valid checksums so the rules
detector can be tested against realistic shapes, but they belong to nobody.
"""

from __future__ import annotations

import random
import re
import string

# IBAN length per country (ISO 13616) for the countries we generate.
IBAN_LENGTHS = {
    "DE": 22,
    "FR": 27,
    "ES": 24,
    "NL": 18,
    "IT": 27,
    "BE": 16,
    "AT": 20,
    "PT": 25,
    "IE": 22,
    "LU": 20,
}

_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.SystemRandom()


def _compact(value: str) -> str:
    return re.sub(r"[\s\-./]", "", value)


# ---------------------------------------------------------------- IBAN


def _iban_mod97(iban: str) -> int:
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97


def validate_iban(value: str) -> bool:
    """Country length table + ISO 7064 mod-97 check."""
    iban = _compact(value).upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]+", iban):
        return False
    expected = IBAN_LENGTHS.get(iban[:2])
    if expected is not None and len(iban) != expected:
        return False
    if not 15 <= len(iban) <= 34:
        return False
    return _iban_mod97(iban) == 1


def generate_iban(country: str = "DE", rng: random.Random | None = None, *, grouped: bool = True) -> str:
    source = _rng(rng)
    country = country.upper()
    length = IBAN_LENGTHS[country]
    if country == "NL":
        bban = "".join(source.choice(string.ascii_uppercase) for _ in range(4)) + "".join(
            source.choice(string.digits) for _ in range(10)
        )
    else:
        bban = "".join(source.choice(string.digits) for _ in range(length - 4))
    check = 98 - _iban_mod97(country + "00" + bban)
    iban = f"{country}{check:02d}{bban}"
    if grouped:
        return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))
    return iban


# ---------------------------------------------------------------- DE Steuer-ID


def _de_taxid_check(first10: str) -> int:
    product = 10
    for ch in first10:
        total = (int(ch) + product) % 10
        if total == 0:
            total = 10
        product = (total * 2) % 11
    check = 11 - product
    return 0 if check == 10 else check


def validate_de_taxid(value: str) -> bool:
    """German Steuerliche Identifikationsnummer: 11 digits, ISO 7064 MOD 11,10."""
    digits = _compact(value)
    if not re.fullmatch(r"[1-9][0-9]{10}", digits):
        return False
    return _de_taxid_check(digits[:10]) == int(digits[10])


def generate_de_taxid(rng: random.Random | None = None, *, grouped: bool = True) -> str:
    source = _rng(rng)
    while True:
        first10 = source.choice("123456789") + "".join(source.choice(string.digits) for _ in range(9))
        counts = [first10.count(d) for d in set(first10)]
        # official rule: exactly one digit repeats (2 or 3 times) in the first ten
        if sorted(counts, reverse=True)[0] in (2, 3) and sum(1 for c in counts if c > 1) == 1:
            break
    digits = first10 + str(_de_taxid_check(first10))
    if grouped:
        return f"{digits[:2]} {digits[2:5]} {digits[5:8]} {digits[8:]}"
    return digits


# ---------------------------------------------------------------- FR NIR (numéro de sécurité sociale)


def validate_fr_nir(value: str) -> bool:
    """French NIR: 13 digits + 2-digit key = 97 - (number mod 97)."""
    digits = _compact(value).upper()
    if not re.fullmatch(r"[12][0-9]{2}(0[1-9]|1[0-2])[0-9AB]{2}[0-9]{6}[0-9]{2}", digits):
        return False
    body = digits[:13].replace("2A", "19").replace("2B", "18")
    return 97 - int(body) % 97 == int(digits[13:])


def generate_fr_nir(rng: random.Random | None = None, *, grouped: bool = True) -> str:
    source = _rng(rng)
    sex = source.choice("12")
    yy = f"{source.randint(40, 99):02d}"
    mm = f"{source.randint(1, 12):02d}"
    dept = f"{source.randint(1, 95):02d}"
    commune = f"{source.randint(1, 999):03d}"
    order = f"{source.randint(1, 999):03d}"
    body = sex + yy + mm + dept + commune + order
    key = f"{97 - int(body) % 97:02d}"
    if grouped:
        return f"{sex} {yy} {mm} {dept} {commune} {order} {key}"
    return body + key


# ---------------------------------------------------------------- ES DNI / NIE


def validate_es_dni(value: str) -> bool:
    """Spanish DNI (8 digits + letter) or NIE (X/Y/Z + 7 digits + letter), mod-23 letter."""
    v = _compact(value).upper()
    m = re.fullmatch(r"([XYZ]?)([0-9]{7,8})([A-Z])", v)
    if not m:
        return False
    prefix, digits, letter = m.groups()
    if prefix:
        if len(digits) != 7:
            return False
        digits = str("XYZ".index(prefix)) + digits
    elif len(digits) != 8:
        return False
    return _DNI_LETTERS[int(digits) % 23] == letter


def generate_es_dni(rng: random.Random | None = None, *, nie: bool = False) -> str:
    source = _rng(rng)
    if nie:
        prefix = source.choice("XYZ")
        digits = "".join(source.choice(string.digits) for _ in range(7))
        letter = _DNI_LETTERS[int(str("XYZ".index(prefix)) + digits) % 23]
        return f"{prefix}{digits}{letter}"
    digits = "".join(source.choice(string.digits) for _ in range(8))
    return f"{digits}{_DNI_LETTERS[int(digits) % 23]}"


# ---------------------------------------------------------------- phones


def generate_phone_eu(country: str = "DE", rng: random.Random | None = None, *, international: bool = True) -> str:
    source = _rng(rng)
    d = lambda n: "".join(source.choice(string.digits) for _ in range(n))  # noqa: E731
    country = country.upper()
    if country == "DE":
        mobile = source.choice(["151", "160", "170", "176", "157"])
        return f"+49 {mobile} {d(8)}" if international else f"0{mobile} {d(8)}"
    if country == "FR":
        first = source.choice("67")
        groups = " ".join(d(2) for _ in range(4))
        return f"+33 {first} {groups}" if international else f"0{first} {groups}"
    if country == "ES":
        first = source.choice("67")
        rest = d(8)
        return (
            f"+34 {first}{rest[:2]} {rest[2:5]} {rest[5:]}"
            if international
            else f"{first}{rest[:2]} {rest[2:5]} {rest[5:]}"
        )
    raise ValueError("country must be DE, FR or ES")
