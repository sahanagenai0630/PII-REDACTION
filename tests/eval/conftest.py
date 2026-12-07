"""Builders for scorer tests. Every value is synthetic (the explain-back sample letter)."""

from __future__ import annotations

from typing import Any

from privacy_gateway.contracts.dataset import DatasetRecord
from privacy_gateway.contracts.span import Span
from tests.contract.conftest import LETTER, LETTER_ENTITIES

__all__ = ["LETTER", "LETTER_ENTITIES", "VALUES", "make_record", "perfect_preds", "pred"]

VALUES = ["Rajesh", "Kumar", "Sunita", "AKRPK4821M", "7394 2618 0533", "98450 12763"]


def make_record(
    doc_id: str = "d000001",
    *,
    text: str = LETTER,
    entities: list[tuple[int, int, str, str]] | None = None,
    lang: str = "en",
    split: str = "dev",
) -> DatasetRecord:
    ents = LETTER_ENTITIES if entities is None else entities
    data: dict[str, Any] = {
        "doc_id": doc_id,
        "template_id": "t_complaint_en_01",
        "split": split,
        "lang": lang,
        "doc_type": "complaint",
        "text": text,
        "entities": [{"start": s, "end": e, "type": t, "value": v, "canonical": v} for s, e, t, v in ents],
        "meta": {"seed": 1, "generator_version": "0.1.0"},
    }
    return DatasetRecord.model_validate(data)


def pred(
    start: int,
    end: int,
    etype: str,
    *,
    text: str = LETTER,
    lang: str = "en",
    validated: bool | None = None,
    source: str | None = None,
) -> Span:
    src = source or ("rule" if validated is not None else "model")
    return Span(
        start=start,
        end=end,
        type=etype,
        text=text[start:end],
        source=src,
        score=0.9,
        lang=lang,
        validated=validated,
    )


def perfect_preds(lang: str = "en") -> list[Span]:
    return [pred(s, e, t, lang=lang) for s, e, t, _ in LETTER_ENTITIES]
