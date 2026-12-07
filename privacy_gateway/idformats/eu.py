"""Generators and validators for the EU identifiers in the project brief (docs/project_brief.md section 7.1).

Same conventions as privacy_gateway/idformats/india.py: `is_<type>_shape` says whether a string has the shape
(the rules detector masks distinctive shapes even when the check fails, hard rule 5),
`validate_<type>` runs the full check, and `generate_<type>` makes a valid synthetic value.
Pass a seeded `random.Random` to the generators so the dataset is reproducible. The generators
are the ones that made dataset v1 (datagen/generate.py, seed 42): their signatures and the order
in which they draw random numbers must not change, or `make data` no longer rebuilds the
committed splits. Validators
ignore whitespace (spaces, tabs, line breaks) and hyphens inside an identifier, and accept
lower case.

Sources for the checks:
- IBAN: ISO 13616 mod-97 (move the first four characters to the end, letters to numbers,
  remainder 1). Lengths per country from docs/project_brief.md 7.1 plus BE, AT, PT, IE and LU (ISO 13616
  registry). Generated BBANs are random digits: valid IBANs, but not nationally valid accounts.
- DE_TAXID (steuerliche Identifikationsnummer, IdNr): ELSTER "Prüfung der Steuer- und
  Steueridentifikationsnummer", Stand 02.09.2026, section 2.2 and the check-digit box on page 8
  (ISO 7064 MOD 11,10). Rules: 11 digits, no leading zero (except test IdNr, which we reject);
  in the first 10 digits exactly one digit appears twice or three times and all others at most
  once; a digit that appears three times must not do so in three directly consecutive places.
  The official examples show two of the three may be adjacent (65929970489 is valid).
- FR_NIR: 13 characters plus a 2-digit key, key = 97 - (number mod 97), with Corsica 2A -> 19
  and 2B -> 18 before computing.
- ES_DNI / NIE: letter = TRWAGMYFPDXBNJZSQVHLCKE[number mod 23]; for an NIE, X/Y/Z become 0/1/2.
- PHONE_EU: country prefix and length for DE (+49), FR (+33) and ES (+34), in international
  (+CC or 00CC) and national formats.
"""

from __future__ import annotations

import random
import re
import string

# ---------------------------------------------------------------------------- helpers


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.SystemRandom()


_SEPARATORS = re.compile(r"[\s\-]+")


def _compact(value: str) -> str:
    """Drop whitespace (incl. line breaks) and hyphens, upper-case."""
    return _SEPARATORS.sub("", value).upper()


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(string.digits) for _ in range(n))


# ---------------------------------------------------------------------------- IBAN

IBAN_LENGTHS: dict[str, int] = {
    "DE": 22,
    "FR": 27,
    "ES": 24,
    "NL": 18,
    "IT": 27,
    "GB": 22,
    "BE": 16,
    "AT": 20,
    "PT": 25,
    "IE": 22,
    "LU": 20,
}
"""Total IBAN length per country (ISO 13616). Other countries are not validated."""

_IBAN_SHAPE_RE = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")


def _iban_number(text: str) -> int:
    return int("".join(str(int(c, 36)) for c in text))


def is_iban_shape(value: str) -> bool:
    """Two letters, two check digits, then 11 to 30 letters or digits; no checksum."""
    return _IBAN_SHAPE_RE.fullmatch(_compact(value)) is not None


def validate_iban(value: str) -> bool:
    """Known country, exact length for that country, and mod-97 == 1."""
    iban = _compact(value)
    if not is_iban_shape(iban) or IBAN_LENGTHS.get(iban[:2]) != len(iban):
        return False
    return _iban_number(iban[4:] + iban[:4]) % 97 == 1


def iban_check_digits(country: str, bban: str) -> str:
    """The two ISO 13616 check digits for a country code and BBAN."""
    return f"{98 - _iban_number(bban.upper() + country.upper() + '00') % 97:02d}"


def _group4(value: str) -> str:
    return " ".join(value[i : i + 4] for i in range(0, len(value), 4))


def generate_iban(country: str = "DE", rng: random.Random | None = None, *, grouped: bool = True) -> str:
    """A synthetic, mod-97-valid IBAN, in groups of four (`grouped=False` for one block)."""
    source = _rng(rng)
    country = country.upper()
    length = IBAN_LENGTHS[country]
    if country in ("NL", "GB"):
        bban = "".join(source.choice(string.ascii_uppercase) for _ in range(4)) + _digits(source, length - 8)
    else:
        bban = _digits(source, length - 4)
    iban = country + iban_check_digits(country, bban) + bban
    return _group4(iban) if grouped else iban


# ---------------------------------------------------------------------------- DE_TAXID

_DE_TAXID_SHAPE_RE = re.compile(r"[1-9][0-9]{10}")


def de_taxid_check_digit(first_ten: str) -> str:
    """ISO 7064 MOD 11,10, exactly as in the ELSTER reference implementation."""
    if re.fullmatch(r"[0-9]{10}", first_ten) is None:
        raise ValueError("need exactly 10 digits")
    product = 10
    for c in first_ten:
        total = (int(c) + product) % 10 or 10
        product = (2 * total) % 11
    check = 11 - product
    return "0" if check == 10 else str(check)


def _de_taxid_digits_ok(first_ten: str) -> bool:
    counts = [first_ten.count(d) for d in string.digits]
    repeated = [(d, c) for d, c in zip(string.digits, counts, strict=True) if c > 1]
    if len(repeated) != 1 or repeated[0][1] not in (2, 3):
        return False
    digit, count = repeated[0]
    return not (count == 3 and digit * 3 in first_ten)


def is_de_taxid_shape(value: str) -> bool:
    """Eleven digits, first not 0; no checksum or digit-repetition check."""
    return _DE_TAXID_SHAPE_RE.fullmatch(_compact(value)) is not None


def validate_de_taxid(value: str) -> bool:
    number = _compact(value)
    if not is_de_taxid_shape(number) or not _de_taxid_digits_ok(number[:10]):
        return False
    return de_taxid_check_digit(number[:10]) == number[10]


def generate_de_taxid(rng: random.Random | None = None, *, grouped: bool = True) -> str:
    """A synthetic IdNr: one digit doubled or tripled (never three in a row), valid check digit.

    Grouped as written on German letters, `12 345 678 901`, unless `grouped=False`.
    """
    source = _rng(rng)
    while True:
        first_ten = source.choice("123456789") + _digits(source, 9)
        if _de_taxid_digits_ok(first_ten):
            break
    number = first_ten + de_taxid_check_digit(first_ten)
    return f"{number[:2]} {number[2:5]} {number[5:8]} {number[8:]}" if grouped else number


# ---------------------------------------------------------------------------- FR_NIR

# month: 01-12, or the INSEE special codes 20-42 and 50-99
_FR_NIR_RE = re.compile(r"[1-478][0-9]{2}(?:0[1-9]|1[0-2]|[23][0-9]|4[0-2]|[5-9][0-9])(?:[0-9]{2}|2[AB])[0-9]{8}")
_FR_NIR_SHAPE_RE = re.compile(r"[1-478][0-9]{4}(?:[0-9]{2}|2[AB])[0-9]{8}")


def fr_nir_key(first_thirteen: str) -> str:
    """key = 97 - (number mod 97), with the Corsica codes 2A and 2B read as 19 and 18."""
    s = first_thirteen.upper()
    dept = s[5:7]
    numeric = s[:5] + {"2A": "19", "2B": "18"}.get(dept, dept) + s[7:]
    if re.fullmatch(r"[0-9]{13}", numeric) is None:
        raise ValueError("need 13 characters: digits, with 2A or 2B allowed as the department")
    return f"{97 - int(numeric) % 97:02d}"


def is_fr_nir_shape(value: str) -> bool:
    """15 characters in NIR layout (department may be 2A or 2B); no key check."""
    return _FR_NIR_SHAPE_RE.fullmatch(_compact(value)) is not None


def validate_fr_nir(value: str) -> bool:
    nir = _compact(value)
    if _FR_NIR_RE.fullmatch(nir) is None:
        return False
    return fr_nir_key(nir[:13]) == nir[13:]


def generate_fr_nir(rng: random.Random | None = None, *, grouped: bool = True) -> str:
    """A synthetic NIR: sex, year, month 01-12, department 01-95, commune, order, key.

    Grouped as on a carte Vitale, `1 85 05 78 006 084 36`, unless `grouped=False`.
    """
    source = _rng(rng)
    sex = source.choice("12")
    yy = f"{source.randint(40, 99):02d}"
    mm = f"{source.randint(1, 12):02d}"
    dept = f"{source.randint(1, 95):02d}"
    commune = f"{source.randint(1, 999):03d}"
    order = f"{source.randint(1, 999):03d}"
    first = sex + yy + mm + dept + commune + order
    key = fr_nir_key(first)
    return f"{sex} {yy} {mm} {dept} {commune} {order} {key}" if grouped else first + key


# ---------------------------------------------------------------------------- ES_DNI / NIE

ES_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
_ES_DNI_RE = re.compile(r"([0-9]{8})([A-Z])")
_ES_NIE_RE = re.compile(r"([XYZ])([0-9]{7})([A-Z])")


def es_dni_letter(number: str) -> str:
    """The control letter for an 8-digit DNI number or an NIE prefix (X, Y, Z) plus 7 digits."""
    n = number.upper()
    if n[:1] in ("X", "Y", "Z"):
        n = str("XYZ".index(n[0])) + n[1:]
    if re.fullmatch(r"[0-9]{8}", n) is None:
        raise ValueError("need 8 digits, or X/Y/Z and 7 digits")
    return ES_DNI_LETTERS[int(n) % 23]


def is_es_dni_shape(value: str) -> bool:
    """DNI (8 digits + letter) or NIE (X/Y/Z + 7 digits + letter); no letter check."""
    v = _compact(value)
    return _ES_DNI_RE.fullmatch(v) is not None or _ES_NIE_RE.fullmatch(v) is not None


def validate_es_dni(value: str) -> bool:
    v = _compact(value)
    if not is_es_dni_shape(v):
        return False
    return es_dni_letter(v[:-1]) == v[-1]


def generate_es_dni(rng: random.Random | None = None, *, nie: bool = False) -> str:
    """A synthetic DNI (or NIE with nie=True) with the correct control letter."""
    source = _rng(rng)
    number = source.choice("XYZ") + _digits(source, 7) if nie else _digits(source, 8)
    return number + es_dni_letter(number)


# ---------------------------------------------------------------------------- PHONE_EU

PHONE_EU_COUNTRIES = ("DE", "FR", "ES")
_PHONE_EU_RES: dict[str, re.Pattern[str]] = {
    # national significant number 6 to 11 digits, not starting with 0
    "DE": re.compile(r"(?:\+49|0049|0)[1-9][0-9]{5,10}"),
    # 9 digits after the prefix or the trunk 0
    "FR": re.compile(r"(?:\+33|0033|0)[1-9][0-9]{8}"),
    # 9 digits starting 6-9; Spain has no trunk 0
    "ES": re.compile(r"(?:\+34|0034)?[6-9][0-9]{8}"),
}
_PHONE_JUNK = re.compile(r"[\s\-./()]+")


def _phone_compact(value: str) -> str:
    # "+49 (0) 151 ..." is common in German letters: the (0) is the trunk prefix, not part of the number
    return _PHONE_JUNK.sub("", value.replace("(0)", ""))


def validate_phone_eu(value: str, country: str | None = None) -> bool:
    """A DE, FR or ES number in international or national format (or only `country`'s formats)."""
    compact = _phone_compact(value)
    countries = (country,) if country else PHONE_EU_COUNTRIES
    for c in countries:
        if c not in _PHONE_EU_RES:
            raise ValueError(f"country must be one of {', '.join(PHONE_EU_COUNTRIES)}")
        if _PHONE_EU_RES[c].fullmatch(compact):
            return True
    return False


def generate_phone_eu(country: str = "DE", rng: random.Random | None = None, *, international: bool = True) -> str:
    """A synthetic mobile number with spaces, e.g. `+49 151 12345678`, `06 12 34 56 78`, `612 345 678`."""
    source = _rng(rng)
    country = country.upper()
    if country == "DE":
        mobile = source.choice(["151", "160", "170", "176", "157"])
        return f"+49 {mobile} {_digits(source, 8)}" if international else f"0{mobile} {_digits(source, 8)}"
    if country == "FR":
        first = source.choice("67")
        groups = " ".join(_digits(source, 2) for _ in range(4))
        return f"+33 {first} {groups}" if international else f"0{first} {groups}"
    if country == "ES":
        first = source.choice("67")
        rest = _digits(source, 8)
        national = f"{first}{rest[:2]} {rest[2:5]} {rest[5:]}"
        return f"+34 {national}" if international else national
    raise ValueError(f"country must be one of {', '.join(PHONE_EU_COUNTRIES)}")
