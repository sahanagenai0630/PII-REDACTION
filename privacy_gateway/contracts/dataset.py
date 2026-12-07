"""Dataset record contract (docs/project_brief.md section 6.4): one letter per JSONL line."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Source, Span


class Split(StrEnum):
    TRAIN = "train"
    DEV = "dev"
    TEST = "test"


class DocType(StrEnum):
    COMPLAINT = "complaint"
    CLAIM_EMAIL = "claim_email"
    DETAIL_UPDATE = "detail_update"
    CHARGE_DISPUTE = "charge_dispute"
    MAIL_THREAD = "mail_thread"
    CHAT_MESSAGE = "chat_message"
    FORWARDED_SIGNATURE = "forwarded_signature"


class GoldEntity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start: int = Field(ge=0)
    end: int = Field(gt=0)
    type: EntityType
    value: str = Field(repr=False)
    canonical: str = Field(repr=False)


class Meta(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seed: int
    generator_version: str
    paraphrase_model: str | None = None
    perturbations: list[str] = Field(default_factory=list)
    canary: bool = False


class DatasetRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: str = Field(pattern=r"^d[0-9]{6}$")
    template_id: str = Field(min_length=1)
    split: Split
    lang: Lang
    doc_type: DocType
    group_id: str | None = None
    hard_case_tags: list[str] = Field(default_factory=list)
    text: str = Field(repr=False, min_length=1)
    entities: list[GoldEntity]
    meta: Meta

    @model_validator(mode="after")
    def _offsets_point_at_values(self) -> DatasetRecord:
        for i, e in enumerate(self.entities):
            if e.end <= e.start or e.end > len(self.text):
                raise ValueError(f"entity {i} ({e.type}) has offsets outside the text")
            if self.text[e.start : e.end] != e.value:
                # never echo the value or the text in the message
                raise ValueError(f"entity {i} ({e.type}) offsets do not match its value")
        return self

    def gold_spans(self) -> list[Span]:
        """The record's entities as gold Spans, for the scorer."""
        return [
            Span(start=e.start, end=e.end, type=e.type, text=e.value, source=Source.GOLD, lang=self.lang)
            for e in self.entities
        ]
