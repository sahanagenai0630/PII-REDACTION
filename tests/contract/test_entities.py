from __future__ import annotations

import pytest

from privacy_gateway.contracts import (
    ENTITY_CLASS,
    LABEL_TYPES,
    MASKED,
    MUST_MASK,
    PLACEHOLDER_LABEL,
    EntityClass,
    EntityType,
    parse_placeholder,
    placeholder,
)


def test_must_mask_set_matches_claude_md_6_2() -> None:
    expected = {
        "NAME", "ADDRESS", "DOB", "PAN", "AADHAAR", "IFSC", "PHONE_IN", "UPI",
        "IBAN", "DE_TAXID", "FR_NIR", "ES_DNI", "PHONE_EU",
        "CARD", "EMAIL", "ACCOUNT_NO", "POLICY_NO", "CLAIM_NO",
    }  # fmt: skip
    assert {t.value for t in MUST_MASK} == expected


def test_stretch_and_unmasked_classes() -> None:
    nice = {t.value for t, c in ENTITY_CLASS.items() if c is EntityClass.NICE}
    us = {"US_SSN", "US_ITIN", "US_EIN", "US_ROUTING", "US_PASSPORT", "PHONE_US"}  # masked, outside the scored set
    assert nice == {"GSTIN", "VOTER_ID", "PASSPORT_IN", "DL_IN", "VAT_ID"} | us
    assert ENTITY_CLASS[EntityType.ORG] is EntityClass.NOT_MASKED
    assert ENTITY_CLASS[EntityType.LOCATION] is EntityClass.NOT_MASKED


def test_every_masked_type_has_a_label_and_unmasked_types_do_not() -> None:
    assert set(PLACEHOLDER_LABEL) == set(MASKED)
    assert EntityType.ORG not in PLACEHOLDER_LABEL


@pytest.mark.parametrize(
    ("entity_type", "label"),
    [
        ("PHONE_IN", "PHONE"), ("PHONE_EU", "PHONE"), ("ACCOUNT_NO", "ACCT"), ("POLICY_NO", "POLICY"),
        ("CLAIM_NO", "CLAIM"), ("DE_TAXID", "TAXID"), ("FR_NIR", "NIR"), ("ES_DNI", "DNI"),
        ("NAME", "NAME"), ("PAN", "PAN"), ("AADHAAR", "AADHAAR"), ("VAT_ID", "VAT_ID"),
    ],
)  # fmt: skip
def test_label_map(entity_type: str, label: str) -> None:
    assert PLACEHOLDER_LABEL[EntityType(entity_type)] == label


def test_shared_label_lists_both_types() -> None:
    assert set(LABEL_TYPES["PHONE"]) == {EntityType.PHONE_IN, EntityType.PHONE_EU, EntityType.PHONE_US}


def test_placeholder_examples_from_the_brief() -> None:
    assert placeholder(EntityType.NAME, 1) == "[NAME_1]"
    assert placeholder(EntityType.ACCOUNT_NO, 1) == "[ACCT_1]"
    assert placeholder(EntityType.PHONE_IN, 2) == "[PHONE_2]"


def test_placeholder_refuses_unmasked_types_and_zero() -> None:
    with pytest.raises(ValueError):
        placeholder(EntityType.ORG, 1)
    with pytest.raises(ValueError):
        placeholder(EntityType.NAME, 0)


@pytest.mark.parametrize("entity_type", sorted(MASKED, key=lambda t: t.value))
def test_placeholder_round_trip(entity_type: EntityType) -> None:
    for number in range(1, 10_001):
        label, parsed_number = parse_placeholder(placeholder(entity_type, number))
        assert label == PLACEHOLDER_LABEL[entity_type]
        assert parsed_number == number
        assert entity_type in LABEL_TYPES[label]


@pytest.mark.parametrize("bad", ["NAME_1", "[name_1]", "[NAME 1]", "[NAME_0]", "[FOO_1]", "[NAME_1", "[ORG_1]"])
def test_parse_placeholder_is_strict(bad: str) -> None:
    # tolerant matching is the restorer's job, not the contract's
    with pytest.raises(ValueError):
        parse_placeholder(bad)
