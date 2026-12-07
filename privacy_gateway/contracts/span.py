"""The Span contract (docs/project_brief.md section 6.1).

Offsets are Python string indices (code points) into the ORIGINAL text, end
exclusive. The UI must slice with Array.from(text), never text.slice.

`text` holds a real value, so it is excluded from repr() and str(): a span that
ends up in a log line by accident shows its type and offsets, never the value
(hard rule 4).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from privacy_gateway.contracts.entities import EntityType


class Lang(StrEnum):
    EN = "en"
    HI = "hi"
    HI_LATN = "hi-Latn"  # Hinglish (romanised Hindi)
    DE = "de"
    FR = "fr"
    ES = "es"


class Source(StrEnum):
    RULE = "rule"
    MODEL = "model"
    LLM = "llm"
    GOLD = "gold"


class Span(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start: int = Field(ge=0)
    end: int = Field(gt=0)
    type: EntityType
    text: str = Field(repr=False)
    source: Source
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    lang: Lang
    validated: bool | None = None
    """True: a rule's validator passed. False: a rule masked it on shape alone
    (checksum failed). None: no validator applies (model, llm, gold)."""

    @model_validator(mode="after")
    def _check(self) -> Span:
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        if len(self.text) != self.end - self.start:
            raise ValueError("text length does not match the offsets")
        if self.validated is not None and self.source is not Source.RULE:
            raise ValueError("only rule spans carry a validated flag")
        if self.source is Source.GOLD and self.score is not None:
            raise ValueError("gold spans have no score")
        if self.source is not Source.GOLD and self.score is None:
            raise ValueError("predicted spans need a score")
        return self

    def matches(self, original: str) -> bool:
        """True when the offsets point at exactly this text in the original."""
        return original[self.start : self.end] == self.text
