"""Global ID formats (US, UK): every generated ID validates, single-digit changes break checksums, test vectors."""

from __future__ import annotations

import random

import pytest

from privacy_gateway.idformats import global_ids as g

SEEDS = range(300)


@pytest.mark.parametrize(
    ("gen", "val"),
    [
        (g.generate_ssn, g.validate_ssn),
        (g.generate_routing, g.validate_routing),
        (g.generate_nino, g.validate_nino),
        (g.generate_sort_code, g.validate_sort_code),
        (g.generate_phone_us, g.validate_phone_intl),
        (g.generate_phone_uk, g.validate_phone_intl),
    ],
)
def test_every_generated_id_validates(gen, val) -> None:  # type: ignore[no-untyped-def]
    rng = random.Random(7)
    for _ in SEEDS:
        assert val(gen(rng))


def test_ssn_rules() -> None:
    assert g.validate_ssn("123-45-6789")
    for bad in ("000-12-3456", "666-12-3456", "900-12-3456", "123-00-4567", "123-45-0000", "123-45-678"):
        assert not g.validate_ssn(bad), bad


def test_routing_checksum_vectors_and_single_digit_changes() -> None:
    assert g.validate_routing("021000021")  # a published ABA test vector
    assert g.validate_routing("011000015")
    rng = random.Random(3)
    for _ in range(100):
        r = g.generate_routing(rng)
        for i in range(9):
            for d in "0123456789":
                if d != r[i]:
                    assert not g.routing_checksum_ok(r[:i] + d + r[i + 1 :])


def test_nino_prefix_rules() -> None:
    assert g.validate_nino("AB 12 34 56 C")
    for bad in ("QQ 12 34 56 C", "DA 12 34 56 A", "GB 12 34 56 A", "AB 12 34 56 E", "AB123456"):
        assert not g.validate_nino(bad), bad


def test_phone_formats() -> None:
    for ok in ("(415) 555-0134", "+1 212 555 0101", "020 7946 0123", "+44 7700 900123", "07700 900456"):
        assert g.validate_phone_intl(ok), ok
    for bad in ("(115) 555-0134", "12345", "+1 212 155 0101"):
        assert not g.validate_phone_intl(bad), bad
