from __future__ import annotations

import random

import pytest

from privacy_gateway.idformats.india import (
    generate_aadhaar,
    generate_card,
    generate_email,
    generate_ifsc,
    generate_pan,
    generate_phone_in,
    generate_upi,
    is_aadhaar_shape,
    is_card_shape,
    is_pan_shape,
    validate_aadhaar,
    validate_card,
    validate_email,
    validate_ifsc,
    validate_pan,
    validate_phone_in,
    validate_upi,
    validate_verhoeff,
    verhoeff_check_digit,
)


def test_pan_shape_is_separate_from_holder_type_check() -> None:
    assert is_pan_shape("ABCDE1234F")
    assert not validate_pan("ABCDE1234F")
    assert validate_pan("AKRPK4821M")
    assert not is_pan_shape("ABCD1234F")


def test_generated_pans_pass_and_invalid_holder_type_fails() -> None:
    rng = random.Random(101)
    for _ in range(500):
        pan = generate_pan(rng)
        assert is_pan_shape(pan)
        assert validate_pan(pan)
    assert not validate_pan("ABCDX1234F")


def test_verhoeff_check_digit_reference_and_aadhaar_generation() -> None:
    assert verhoeff_check_digit("236") == "3"
    assert validate_verhoeff("2363")

    rng = random.Random(102)
    for _ in range(500):
        aadhaar = generate_aadhaar(rng)
        assert len(aadhaar) == 12
        assert aadhaar[0] in "23456789"
        assert is_aadhaar_shape(aadhaar)
        assert validate_aadhaar(aadhaar)
        assert validate_verhoeff(aadhaar)
        for index, digit in enumerate(aadhaar):
            replacement = str((int(digit) + 1) % 10)
            changed = aadhaar[:index] + replacement + aadhaar[index + 1 :]
            assert is_aadhaar_shape(changed)
            assert not validate_aadhaar(changed)

    assert not is_aadhaar_shape("1234")


def test_aadhaar_accepts_spaces_and_hyphens() -> None:
    aadhaar = generate_aadhaar(random.Random(110))
    assert validate_aadhaar(f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}")
    assert validate_aadhaar(f"{aadhaar[:4]}-{aadhaar[4:8]}-{aadhaar[8:]}")


def test_ifsc_generation_and_bank_prefix_validation() -> None:
    rng = random.Random(103)
    for _ in range(500):
        ifsc = generate_ifsc(rng)
        assert len(ifsc) == 11
        assert ifsc[4] == "0"
        assert validate_ifsc(ifsc)
    assert not validate_ifsc("ZZZZ0123456")
    assert not validate_ifsc("SBIN1123456")


@pytest.mark.parametrize("prefix", ["", "+91", "91", "0"])
def test_phone_in_generates_and_validates_supported_prefixes(prefix: str) -> None:
    phone = generate_phone_in(random.Random(104), prefix=prefix)
    assert validate_phone_in(phone)
    assert validate_phone_in("+91 98450-12763")
    assert not validate_phone_in("+91 58450 12763")
    assert not validate_phone_in("984501276")


def test_phone_in_rejects_unknown_generator_prefix() -> None:
    with pytest.raises(ValueError):
        generate_phone_in(prefix="+1")


def test_upi_generation_and_known_psp_validation() -> None:
    rng = random.Random(105)
    for _ in range(500):
        assert validate_upi(generate_upi(rng))
    assert validate_upi("synthetic.user@okhdfcbank")
    assert not validate_upi("synthetic.user@unknownpsp")
    assert not validate_upi("bad handle@oksbi")


def test_card_luhn_generation_and_single_digit_mutations() -> None:
    assert validate_card("4111111111111111")
    assert validate_card("4111 1111-1111 1111")
    assert not validate_card("4111111111111112")
    assert validate_card("6011111111111117")
    assert validate_card("378282246310005")
    assert not validate_card("3011111111111117")

    rng = random.Random(106)
    for length in range(13, 20):
        card = generate_card(rng, length=length)
        assert len(card) == length
        assert validate_card(card)
        for index, digit in enumerate(card):
            replacement = str((int(digit) + 1) % 10)
            changed = card[:index] + replacement + card[index + 1 :]
            assert not validate_card(changed)


def test_card_shape_is_independent_of_luhn_validation() -> None:
    assert is_card_shape("4111111111111112")
    assert not validate_card("4111111111111112")
    assert not is_card_shape("411111111111")


def test_card_generator_rejects_invalid_length() -> None:
    with pytest.raises(ValueError):
        generate_card(length=20)


def test_email_generation_uses_reserved_domain() -> None:
    rng = random.Random(107)
    for _ in range(500):
        email = generate_email(rng)
        assert email.endswith("@example.invalid")
        assert validate_email(email)
    assert validate_email("synthetic.user+test@example.invalid")
    assert not validate_email("missing-at-sign.example.invalid")
    assert not validate_email("synthetic@localhost")
