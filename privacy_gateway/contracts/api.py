"""Gateway API contract (docs/project_brief.md section 6.3).

Request texts are hidden from repr(). Errors use ErrorResponse and must never
echo the input text; the gateway turns validation errors into that shape.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from privacy_gateway.contracts.entities import MASKED, PLACEHOLDER_LABEL, PLACEHOLDER_RE
from privacy_gateway.contracts.span import Lang, Span

MAX_TEXT_CHARS = 50_000


class System(StrEnum):
    A = "A"  # rules only
    B = "B"  # model only
    C = "C"  # hybrid
    D = "D"  # hybrid + escalation
    BLLM = "BLLM"  # stretch: small LLM only


class Task(StrEnum):
    SUMMARISE = "summarise"
    CLASSIFY_INTENT = "classify_intent"
    DRAFT_REPLY = "draft_reply"


class HoldReason(StrEnum):
    UNCERTAIN_BAND = "uncertain_band"
    LEFTOVER_SCAN = "leftover_scan"
    HINGLISH_LOW_CONFIDENCE = "hinglish_low_confidence"
    UNVALIDATED_SHAPE_NO_CUE = "unvalidated_shape_no_cue"


class ComponentStatus(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RedactedSpan(Span):
    """A detected span plus the placeholder it was replaced with in redacted_text.

    PROPOSED 25 Nov (decision log), pending Suraj's agreement. Lets the demo UI
    link each highlight in the original to its placeholder without guessing.
    None only for types that are recorded but never masked (ORG, LOCATION).
    """

    placeholder: str | None = None

    @model_validator(mode="after")
    def _check_placeholder(self) -> RedactedSpan:
        if self.type in MASKED:
            if self.placeholder is None:
                raise ValueError("masked spans need their placeholder")
            m = PLACEHOLDER_RE.fullmatch(self.placeholder)
            if not m or m.group(1) != PLACEHOLDER_LABEL[self.type]:
                raise ValueError("placeholder label does not match the span type")
        elif self.placeholder is not None:
            raise ValueError("types that are never masked have no placeholder")
        return self


class RedactRequest(_Model):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS, repr=False)
    system: System
    lang_hint: Lang | None = None
    group_id: str | None = None


class RedactResponse(_Model):
    request_id: UUID
    redacted_text: str
    spans: list[RedactedSpan]
    held: bool
    hold_reasons: list[HoldReason] = Field(default_factory=list)


class RestoreRequest(_Model):
    request_id: UUID
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


class RestoreResponse(_Model):
    restored_text: str = Field(repr=False)
    restored: list[str] = Field(default_factory=list, description="placeholders put back")
    unrestored: list[str] = Field(default_factory=list, description="placeholders from this request left in the text")
    invented: list[str] = Field(default_factory=list, description="placeholders not in this request's map")
    ambiguous: list[str] = Field(default_factory=list, description="placeholders that could match two values")


class RoundtripRequest(_Model):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS, repr=False)
    system: System
    task: Task
    lang_hint: Lang | None = None


class RoundtripResponse(_Model):
    request_id: UUID
    spans: list[RedactedSpan]
    redacted_text: str
    held: bool
    hold_reasons: list[HoldReason] = Field(default_factory=list)
    llm_reply: str
    restored_text: str | None = Field(default=None, repr=False, description="only for the restore role")
    restore: RestoreResponse | None = Field(default=None, description="only for the restore role")


class HealthResponse(_Model):
    status: ComponentStatus
    detector: ComponentStatus
    model: ComponentStatus
    ollama: ComponentStatus
    vault: ComponentStatus
    proxy: ComponentStatus


class ErrorDetail(_Model):
    code: str
    message: str


class ErrorResponse(_Model):
    error: ErrorDetail
