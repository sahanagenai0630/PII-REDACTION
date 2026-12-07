from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from privacy_gateway.contracts import DatasetRecord, Source


def test_record_parses_and_round_trips_as_jsonl(record_dict: dict) -> None:
    rec = DatasetRecord.model_validate(record_dict)
    line = rec.model_dump_json()
    assert "\n" not in line  # one letter per JSONL line
    assert DatasetRecord.model_validate(json.loads(line)) == rec


def test_gold_spans(record_dict: dict) -> None:
    rec = DatasetRecord.model_validate(record_dict)
    spans = rec.gold_spans()
    assert len(spans) == 7
    assert all(s.source is Source.GOLD and s.score is None and s.matches(rec.text) for s in spans)


def test_wrong_offsets_rejected_without_echoing_values(record_dict: dict) -> None:
    record_dict["entities"][1]["start"] += 1
    record_dict["entities"][1]["end"] += 1
    with pytest.raises(ValidationError) as err:
        DatasetRecord.model_validate(record_dict)
    msg = str(err.value).split("[type=")[0]
    assert "offsets do not match" in msg
    assert "AKRPK4821M" not in msg


def test_offsets_past_the_end_rejected(record_dict: dict) -> None:
    record_dict["entities"][0]["end"] = len(record_dict["text"]) + 5
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(record_dict)


@pytest.mark.parametrize(
    ("field", "value"),
    [("doc_id", "doc1"), ("split", "holdout"), ("lang", "nl"), ("doc_type", "memo")],
)
def test_bad_fields_rejected(record_dict: dict, field: str, value: str) -> None:
    record_dict[field] = value
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(record_dict)


def test_text_not_in_repr(record_dict: dict) -> None:
    rec = DatasetRecord.model_validate(record_dict)
    assert "Rajesh" not in repr(rec)
    assert "AKRPK4821M" not in repr(rec)
