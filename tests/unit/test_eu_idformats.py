"""EU identifier generators and validators (CLAUDE.md 7.1). Every value is synthetic or an official
illustration: the IBAN vectors are the ones in CLAUDE.md, the IdNr vectors are the illustrative
numbers in ELSTER's "Prüfung der Steuer- und Steueridentifikationsnummer" (Stand 02.09.2026, table 2-1),
and the DNI/NIE vectors are the standard textbook examples."""

from __future__ import annotations

import random

import pytest

from idformats.eu import (
    ES_DNI_LETTERS,
    IBAN_LENGTHS,
    _es_control_digit,
    _fr_rib_key,
    de_taxid_check_digit,
    es_dni_letter,
    fr_nir_key,
    generate_de_taxid,
    generate_es_dni,
    generate_fr_nir,
    generate_iban,
    generate_phone_eu,
    is_de_taxid_shape,
    is_es_dni_shape,
    is_fr_nir_shape,
    is_iban_shape,
    validate_de_taxid,
    validate_es_dni,
    validate_fr_nir,
    validate_iban,
    validate_phone_eu,
)

N = 500


def _mutations(value: str) -> list[str]:
    """Every single-digit change (+1 mod 10) of the digits in a value."""
    return [value[:i] + str((int(c) + 1) % 10) + value[i + 1 :] for i, c in enumerate(value) if c.isdigit()]


def _split_forms(value: str) -> list[str]:
    mid = len(value) // 2
    return [value[:mid] + " " + value[mid:], value[:mid] + "-" + value[mid:], value[:mid] + "\n" + value[mid:]]


# ---- IBAN ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "iban", ["DE89 3704 0044 0532 0130 00", "GB82 WEST 1234 5698 7654 32", "de89370400440532013000"]
)
def test_iban_reference_vectors(iban: str) -> None:
    assert validate_iban(iban)


@pytest.mark.parametrize("country", sorted(IBAN_LENGTHS))
def test_generated_ibans_validate_and_every_digit_change_fails(country: str) -> None:
    rng = random.Random(201)
    for _ in range(N // 5):
        iban = generate_iban(rng, country=country)
        assert len(iban) == IBAN_LENGTHS[country] and validate_iban(iban)
        assert all(validate_iban(form) for form in _split_forms(iban))
        for changed in _mutations(iban):
            assert is_iban_shape(changed)
            assert not validate_iban(changed)


def test_generated_french_and_spanish_bbans_are_nationally_valid() -> None:
    rng = random.Random(202)
    for _ in range(N):
        fr = generate_iban(rng, country="FR")[4:]
        assert _fr_rib_key(fr[:5], fr[5:10], fr[10:21]) == fr[21:]
        es = generate_iban(rng, country="ES")[4:]
        assert es[8] == _es_control_digit("00" + es[:8]) and es[9] == _es_control_digit(es[10:])


def test_iban_wrong_length_or_unknown_country_fails_but_keeps_its_shape() -> None:
    assert not validate_iban("DE89 3704 0044 0532 0130 0")  # one short
    at = "AT61 1904 3002 3457 3201"  # valid Austrian IBAN shape; Austria is not in our length table
    assert is_iban_shape(at) and not validate_iban(at)
    assert not is_iban_shape("DE89 3704")


# ---- DE_TAXID -----------------------------------------------------------------------------


@pytest.mark.parametrize("idnr", ["86095742719", "47036892816", "65929970489", "57549285017", "25768131411"])
def test_de_taxid_official_examples(idnr: str) -> None:
    assert validate_de_taxid(idnr)
    assert validate_de_taxid(f"{idnr[:2]} {idnr[2:5]} {idnr[5:8]} {idnr[8:]}")


def test_de_taxid_test_ids_with_leading_zero_are_refused() -> None:
    # ELSTER's test IdNr: correct check digit, but a leading 0 is only allowed for test numbers
    assert de_taxid_check_digit("0247629135") == "8"
    assert not validate_de_taxid("02476291358") and not is_de_taxid_shape("02476291358")


@pytest.mark.parametrize(
    ("first_ten", "ok"),
    [
        ("1123456789", True),  # one digit twice
        ("1213145678", True),  # one digit three times, never three in a row
        ("6592997048", True),  # three times with two adjacent (official example) is allowed
        ("1112345678", False),  # three in a row
        ("1234567890", False),  # no repeated digit
        ("1122345678", False),  # two different digits repeated
        ("1111234567", False),  # four times
    ],
)
def test_de_taxid_digit_repetition_rule(first_ten: str, ok: bool) -> None:
    assert validate_de_taxid(first_ten + de_taxid_check_digit(first_ten)) is ok


def test_de_taxid_hand_computed_check_digit() -> None:
    # 1123456789: products 2, 6, 5, 5, 7, 4, 9, 1, 7, 1 -> 11 - 1 = 10 -> check digit 0
    assert de_taxid_check_digit("1123456789") == "0"


def test_generated_de_taxids_validate_and_every_digit_change_fails() -> None:
    rng = random.Random(203)
    triples = 0
    for _ in range(N):
        idnr = generate_de_taxid(rng)
        assert validate_de_taxid(idnr)
        assert all(validate_de_taxid(form) for form in _split_forms(idnr))
        triples += max(idnr[:10].count(d) for d in "0123456789") == 3
        for changed in _mutations(idnr):
            assert not validate_de_taxid(changed)
    assert triples > 0  # the generator also makes the three-times form


# ---- FR_NIR -------------------------------------------------------------------------------


def test_fr_nir_key_makes_the_number_divisible_by_97() -> None:
    rng = random.Random(204)
    for _ in range(N):
        nir = generate_fr_nir(rng)
        numeric = nir[:5] + {"2A": "19", "2B": "18"}.get(nir[5:7], nir[5:7]) + nir[7:13]
        assert (int(numeric) + int(nir[13:])) % 97 == 0


def test_fr_nir_corsica_codes_are_read_as_19_and_18() -> None:
    assert fr_nir_key("185052A006084") == fr_nir_key("1850519006084")
    assert fr_nir_key("185052B006084") == fr_nir_key("1850518006084")
    nir = "185052A006084" + fr_nir_key("185052A006084")
    assert validate_fr_nir(nir) and validate_fr_nir(nir.lower())
    assert validate_fr_nir(f"{nir[0]} {nir[1:3]} {nir[3:5]} {nir[5:7]} {nir[7:10]} {nir[10:13]} {nir[13:]}")


def test_generated_fr_nirs_validate_and_every_digit_change_fails() -> None:
    rng = random.Random(205)
    corsica = 0
    for _ in range(N):
        nir = generate_fr_nir(rng)
        assert len(nir) == 15 and validate_fr_nir(nir)
        assert all(validate_fr_nir(form) for form in _split_forms(nir))
        corsica += nir[5:7] in ("2A", "2B")
        for changed in _mutations(nir):
            assert not validate_fr_nir(changed)
    assert corsica > 0


def test_fr_nir_shape_is_separate_from_the_key() -> None:
    nir = generate_fr_nir(random.Random(206))
    wrong = nir[:13] + f"{(int(nir[13:]) + 1) % 100:02d}"
    assert is_fr_nir_shape(wrong) and not validate_fr_nir(wrong)
    bad_first = "5" + nir[1:13]  # first character must be 1, 2, 3, 4, 7 or 8, even with a correct key
    assert not validate_fr_nir(bad_first + fr_nir_key(bad_first))
    bad_month = nir[:3] + "13" + nir[5:13]
    assert not validate_fr_nir(bad_month + fr_nir_key(bad_month))


# ---- ES_DNI / NIE -------------------------------------------------------------------------


@pytest.mark.parametrize("dni", ["12345678Z", "12345678-z", "X1234567L", "x-1234567-l"])
def test_es_dni_reference_vectors(dni: str) -> None:
    assert validate_es_dni(dni)


def test_es_dni_letter_table_and_nie_prefixes() -> None:
    assert len(ES_DNI_LETTERS) == 23 and len(set(ES_DNI_LETTERS)) == 23
    assert es_dni_letter("Y1234567") == es_dni_letter("11234567")
    assert es_dni_letter("Z1234567") == es_dni_letter("21234567")


@pytest.mark.parametrize("nie", [False, True])
def test_generated_es_ids_validate_and_every_digit_change_fails(nie: bool) -> None:
    rng = random.Random(207)
    for _ in range(N):
        dni = generate_es_dni(rng, nie=nie)
        assert validate_es_dni(dni) and (dni[0] in "XYZ") is nie
        for changed in _mutations(dni):
            assert is_es_dni_shape(changed) and not validate_es_dni(changed)


def test_es_dni_shape_is_separate_from_the_letter() -> None:
    assert is_es_dni_shape("12345678A") and not validate_es_dni("12345678A")
    assert not is_es_dni_shape("1234567Z") and not is_es_dni_shape("W1234567L")


# ---- PHONE_EU -----------------------------------------------------------------------------


@pytest.mark.parametrize("country", ["DE", "FR", "ES"])
@pytest.mark.parametrize("international", [True, False])
def test_generated_eu_phones_validate(country: str, international: bool) -> None:
    rng = random.Random(208)
    for _ in range(N // 5):
        phone = generate_phone_eu(rng, country=country, international=international)
        assert validate_phone_eu(phone) and validate_phone_eu(phone, country)


@pytest.mark.parametrize(
    ("phone", "country"),
    [
        ("+49 (0) 151 2345 6789", "DE"),
        ("0049 30 1234567", "DE"),
        ("030/1234567", "DE"),
        ("+33 6 12 34 56 78", "FR"),
        ("06.12.34.56.78", "FR"),
        ("+34 612 345 678", "ES"),
        ("612-345-678", "ES"),
    ],
)
def test_written_eu_phone_formats(phone: str, country: str) -> None:
    assert validate_phone_eu(phone, country)


def test_eu_phone_rejects_wrong_lengths_and_prefixes() -> None:
    assert not validate_phone_eu("+33 6 12 34 56 7")  # one digit short
    assert not validate_phone_eu("+34 512 345 678")  # Spanish numbers start 6 to 9
    assert not validate_phone_eu("+44 20 7946 0000")  # not DE, FR or ES
    assert not validate_phone_eu("+34 612 345 678", "FR")
    with pytest.raises(ValueError):
        validate_phone_eu("+33 6 12 34 56 78", "IT")
    with pytest.raises(ValueError):
        generate_phone_eu(country="IT")
