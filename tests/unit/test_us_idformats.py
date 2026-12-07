"""United States identifiers: validators (idformats/us.py) and rules (engine/rules.py). Made-up values."""

from __future__ import annotations

import pytest

from privacy_gateway import EgressBlocked, Gateway
from privacy_gateway.engine import rules
from privacy_gateway.engine.detect import detect
from privacy_gateway.idformats import us


def found(text: str) -> set[tuple[str, str]]:
    return {(s.type, text[s.start : s.end]) for s in rules.detect_ids(text)}


# ---------------------------------------------------------------- validators
@pytest.mark.parametrize("value", ["412-55-9083", "412 55 9083", "412559083", "001-01-0001", "899-99-9999"])
def test_ssn_in_an_issued_range(value: str) -> None:
    assert us.validate_ssn(value)


@pytest.mark.parametrize(
    "value",
    [
        "000-12-3456",
        "666-12-3456",
        "900-12-3456",
        "987-65-4320",
        "412-00-9083",
        "412-55-0000",
        "41255908",
        "4125590831",
    ],
)
def test_ssn_never_issued_or_wrong_length(value: str) -> None:
    assert not us.validate_ssn(value)


def test_itin_ranges_and_no_overlap_with_ssn() -> None:
    for value in ("912-70-1234", "950-50-0000", "999-88-1234", "900-94-1234"):
        assert us.validate_itin(value) and not us.validate_ssn(value)
    for value in ("912-49-1234", "912-66-1234", "912-89-1234", "912-93-1234", "812-70-1234"):
        assert not us.validate_itin(value)


def test_routing_checksum_and_prefix() -> None:
    assert us.validate_routing("021000021") and us.validate_routing("011401533") and us.validate_routing("0210 0002 1")
    assert not us.validate_routing("021000022")  # checksum
    assert not us.validate_routing("500000005")  # checksum passes, prefix 50 is not assigned
    assert not us.validate_routing("02100002")


def test_phone_shapes() -> None:
    for value in ("(614) 555-0147", "614-555-0147", "+1 415.555.2671", "1 415 555 2671"):
        assert us.validate_phone_us(value)
    for value in ("(114) 555-0147", "614-155-0147", "614-555-014"):
        assert not us.validate_phone_us(value)


# ---------------------------------------------------------------- rules
def test_a_hyphenated_ssn_is_masked_without_a_cue() -> None:
    assert ("US_SSN", "412-55-9083") in found("Applicant 412-55-9083 called today.")


def test_plain_nine_digits_need_a_cue() -> None:
    assert ("US_SSN", "412559083") in found("My social security number is 412559083.")
    assert ("US_SSN", "412 55 9083") in found("SSN 412 55 9083")
    assert not any(t == "US_SSN" for t, _ in found("Your reference is 412559083."))


def test_a_never_issued_number_called_an_ssn_is_still_masked() -> None:
    spans = [s for s in rules.detect_ids("SSN: 000-12-3456") if s.type == "US_SSN"]
    assert len(spans) == 1 and spans[0].validated is False


def test_itin_ein_routing_passport() -> None:
    text = (
        "ITIN 912-70-1234. Employer EIN 12-3456789. Routing number 021000021, account number 123456789012. "
        "Passport number 512345678, passport no. A12345678."
    )
    got = found(text)
    assert {
        ("US_ITIN", "912-70-1234"),
        ("US_EIN", "12-3456789"),
        ("US_ROUTING", "021000021"),
        ("ACCOUNT_NO", "123456789012"),
        ("US_PASSPORT", "512345678"),
        ("US_PASSPORT", "A12345678"),
    } <= got


def test_ein_and_routing_shapes_alone_are_left() -> None:
    got = found("Invoice 12-3456789 for batch 021000021.")
    assert not any(t in ("US_EIN", "US_ROUTING") for t, _ in got)


def test_a_wrong_checksum_after_a_routing_cue_is_masked_as_shape_only() -> None:
    spans = [s for s in rules.detect_ids("ABA 021000022") if s.type == "US_ROUTING"]
    assert len(spans) == 1 and spans[0].validated is False


@pytest.mark.parametrize(
    "phone", ["(614) 555-0147", "614-555-0147", "+1 415-555-2671", "415.555.2671", "1 (415) 555-2671"]
)
def test_us_phone_formats(phone: str) -> None:
    assert ("PHONE_US", phone) in found(f"Call me on {phone} after five.")


def test_other_numbers_are_not_mistaken_for_us_ones() -> None:
    text = "Card 4539 1488 0343 6467, Aadhaar 2345 6789 0124, IBAN DE89 3704 0044 0532 0130 00, on 2024-10-14, POL-123-45-6789."
    assert not any(t.startswith("US_") or t == "PHONE_US" for t, _ in found(text))


def test_an_indian_mobile_keeps_its_whole_number() -> None:
    text = "Mobile +91 987 654 3210."
    spans, _ = detect(text, "A", "en")
    assert [(s.type.value, s.text) for s in spans] == [("PHONE_IN", "+91 987 654 3210")]


# ---------------------------------------------------------------- through the component
def test_round_trip_and_outgoing_check() -> None:
    gw = Gateway("rules")
    r = gw.redact("SSN 412-55-9083, phone (614) 555-0147, routing number 021000021.")
    assert r.text == "SSN [SSN_1], phone [PHONE_1], routing number [ROUTING_1]."
    assert gw.restore(r.request_id, "We verified [SSN_1].").text == "We verified 412-55-9083."
    with pytest.raises(EgressBlocked) as e:
        gw.guard("the applicant's number is 412-55-9083")
    assert e.value.types == ["US_SSN"]
