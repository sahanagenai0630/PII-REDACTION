"""Generators and validators for India-specific identifiers in the project brief."""

from __future__ import annotations

import random
import re
import string

PAN_HOLDER_TYPES = frozenset("PCHFATBLJG")
IFSC_BANK_CODES = frozenset(
    {
        "SBIN",
        "HDFC",
        "ICIC",
        "UTIB",
        "KKBK",
        "PUNB",
        "BARB",
        "CNRB",
        "UBIN",
        "IDIB",
        "YESB",
        "INDB",
    }
)
UPI_PSP_HANDLES = frozenset(
    {
        "okhdfcbank",
        "okicici",
        "oksbi",
        "okaxis",
        "ybl",
        "ibl",
        "axl",
        "paytm",
        "upi",
    }
)

_PAN_RE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
_AADHAAR_RE = re.compile(r"[0-9]{12}")
_IFSC_RE = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
_PHONE_RE = re.compile(r"(?:\+?91|0)?[6-9][0-9]{9}")
_UPI_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}@[A-Za-z0-9.-]+")
_CARD_RE = re.compile(r"[0-9]{13,19}")
_EMAIL_RE = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)

_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)

_CARD_PREFIXES = ("4", "51", "52", "53", "54", "55", "2221", "2720", "34", "37", "60", "65", "81", "82", "508")
_RUPAY_PREFIXES = ("60", "65", "81", "82", "508")


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.SystemRandom()


def _digits(value: str) -> str:
    return value.replace(" ", "").replace("-", "")


def is_pan_shape(value: str) -> bool:
    """Return whether a value has PAN shape, independent of holder-type validity."""
    return _PAN_RE.fullmatch(value) is not None


def validate_pan(value: str) -> bool:
    """Validate PAN shape and the fourth-character holder-type check."""
    return is_pan_shape(value) and value[3] in PAN_HOLDER_TYPES


def generate_pan(rng: random.Random | None = None) -> str:
    """Generate a synthetic PAN with a valid holder-type character."""
    source = _rng(rng)
    return (
        "".join(source.choice(string.ascii_uppercase) for _ in range(3))
        + source.choice(tuple(sorted(PAN_HOLDER_TYPES)))
        + source.choice(string.ascii_uppercase)
        + "".join(source.choice(string.digits) for _ in range(4))
        + source.choice(string.ascii_uppercase)
    )


def verhoeff_check_digit(number: str) -> str:
    """Return the Verhoeff check digit for a non-empty decimal string."""
    if re.fullmatch(r"[0-9]+", number) is None:
        raise ValueError("number must contain decimal digits")
    checksum = 0
    for index, digit in enumerate(reversed(number)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[(index + 1) % 8][int(digit)]]
    return str(_VERHOEFF_INV[checksum])


def is_aadhaar_shape(value: str) -> bool:
    """Return whether a value contains exactly 12 digits, independent of checksum."""
    return _AADHAAR_RE.fullmatch(_digits(value)) is not None


def validate_verhoeff(number: str) -> bool:
    """Return whether a non-empty decimal string has a valid Verhoeff checksum."""
    if re.fullmatch(r"[0-9]+", number) is None:
        return False
    checksum = 0
    for index, digit in enumerate(reversed(number)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[index % 8][int(digit)]]
    return checksum == 0


def validate_aadhaar(value: str) -> bool:
    """Validate a 12-digit Aadhaar shape, first digit, and Verhoeff checksum."""
    number = _digits(value)
    if not is_aadhaar_shape(number) or number[0] not in "23456789":
        return False
    return validate_verhoeff(number)


def generate_aadhaar(rng: random.Random | None = None) -> str:
    """Generate a synthetic Aadhaar number with a valid Verhoeff checksum."""
    source = _rng(rng)
    body = source.choice("23456789") + "".join(source.choice(string.digits) for _ in range(10))
    return body + verhoeff_check_digit(body)


def validate_ifsc(value: str) -> bool:
    """Validate IFSC shape and its bank-code prefix against the project list."""
    return _IFSC_RE.fullmatch(value) is not None and value[:4] in IFSC_BANK_CODES


def generate_ifsc(rng: random.Random | None = None) -> str:
    """Generate a synthetic IFSC using a listed bank-code prefix."""
    source = _rng(rng)
    suffix = "".join(source.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    return source.choice(tuple(sorted(IFSC_BANK_CODES))) + "0" + suffix


def validate_phone_in(value: str) -> bool:
    """Validate an Indian phone number with an optional country or trunk prefix."""
    compact = value.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    return _PHONE_RE.fullmatch(compact) is not None


def generate_phone_in(rng: random.Random | None = None, *, prefix: str = "+91") -> str:
    """Generate a synthetic Indian phone number with an optional +91/91/0 prefix."""
    if prefix not in {"", "+91", "91", "0"}:
        raise ValueError("prefix must be '', '+91', '91', or '0'")
    source = _rng(rng)
    national = source.choice("6789") + "".join(source.choice(string.digits) for _ in range(9))
    return prefix + national


def validate_upi(value: str) -> bool:
    """Validate UPI handle structure and a known PSP suffix."""
    if _UPI_RE.fullmatch(value) is None:
        return False
    return value.rsplit("@", 1)[1].lower() in UPI_PSP_HANDLES


def generate_upi(rng: random.Random | None = None) -> str:
    """Generate a synthetic UPI handle using a known PSP suffix."""
    source = _rng(rng)
    handle = "".join(source.choice(string.ascii_lowercase + string.digits) for _ in range(10))
    return f"{handle}@{source.choice(tuple(sorted(UPI_PSP_HANDLES)))}"


def _has_card_prefix(number: str) -> bool:
    if number.startswith("4") or number.startswith(("34", "37")):
        return True
    if number[:2].isdigit() and 51 <= int(number[:2]) <= 55:
        return True
    if number[:4].isdigit() and 2221 <= int(number[:4]) <= 2720:
        return True
    return number.startswith(_RUPAY_PREFIXES)


def validate_card(value: str) -> bool:
    """Validate a 13-19 digit card number with a known IIN prefix and Luhn check."""
    number = _digits(value)
    if _CARD_RE.fullmatch(number) is None or not _has_card_prefix(number):
        return False
    checksum = 0
    parity = len(number) % 2
    for index, char in enumerate(number):
        digit = int(char)
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def generate_card(rng: random.Random | None = None, *, length: int = 16) -> str:
    """Generate a synthetic Luhn-valid card number with a supported IIN prefix."""
    if not 13 <= length <= 19:
        raise ValueError("length must be between 13 and 19")
    source = _rng(rng)
    prefix = source.choice(_CARD_PREFIXES)
    body = prefix + "".join(source.choice(string.digits) for _ in range(length - len(prefix) - 1))
    for check_digit in string.digits:
        candidate = body + check_digit
        if validate_card(candidate):
            return candidate
    raise RuntimeError("could not generate a Luhn check digit")


def validate_email(value: str) -> bool:
    """Validate a practical RFC-style email structure for synthetic data."""
    return len(value) <= 254 and _EMAIL_RE.fullmatch(value) is not None


def generate_email(rng: random.Random | None = None) -> str:
    """Generate a synthetic email address under the reserved example.invalid domain."""
    source = _rng(rng)
    local = "".join(source.choice(string.ascii_lowercase + string.digits) for _ in range(12))
    return f"{local}@example.invalid"


def is_card_shape(value: str) -> bool:
    """Return whether a value has a card-like digit shape, regardless of Luhn."""
    return _CARD_RE.fullmatch(_digits(value)) is not None
