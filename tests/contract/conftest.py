"""Shared fixtures. Every value here is synthetic (the explain-back sample letter)."""

from __future__ import annotations

import pytest

LETTER = (
    "Dear Sir,\n"
    "I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 7394 2618 0533. Rs 45,000 was debited from my "
    "account ending 4521 on 3 Nov without my consent.\n"
    "Mera naam Rajesh Kumar hai, please meri patni Sunita ji ko bhi +91 98450 12763 par call karein."
)

# (start, end, type, value) for the sample letter, as in docs/explain_back.md
LETTER_ENTITIES = [
    (15, 27, "NAME", "Rajesh Kumar"),
    (33, 43, "PAN", "AKRPK4821M"),
    (53, 67, "AADHAAR", "7394 2618 0533"),
    (114, 118, "ACCOUNT_NO", "4521"),
    (158, 170, "NAME", "Rajesh Kumar"),
    (194, 200, "NAME", "Sunita"),
    (211, 226, "PHONE_IN", "+91 98450 12763"),
]


@pytest.fixture
def letter() -> str:
    return LETTER


@pytest.fixture
def record_dict() -> dict:
    return {
        "doc_id": "d000001",
        "template_id": "t_complaint_en_01",
        "split": "dev",
        "lang": "en",
        "doc_type": "complaint",
        "group_id": None,
        "hard_case_tags": ["honorific", "third_party"],
        "text": LETTER,
        "entities": [
            {"start": s, "end": e, "type": t, "value": v, "canonical": v.replace(" ", "")}
            for s, e, t, v in LETTER_ENTITIES
        ],
        "meta": {
            "seed": 42,
            "generator_version": "0.1.0",
            "paraphrase_model": None,
            "perturbations": [],
            "canary": False,
        },
    }
