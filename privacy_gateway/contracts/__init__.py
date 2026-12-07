"""Shared contracts: the one place every component imports its data shapes from.

Changing anything here changes a frozen contract: it needs a decision log entry
in TRACKER.md (docs/project_brief.md hard rule 10).
"""

from privacy_gateway.contracts.api import (
    ComponentStatus,
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    HoldReason,
    RedactedSpan,
    RedactRequest,
    RedactResponse,
    RestoreRequest,
    RestoreResponse,
    RoundtripRequest,
    RoundtripResponse,
    System,
    Task,
)
from privacy_gateway.contracts.dataset import DatasetRecord, DocType, GoldEntity, Meta, Split
from privacy_gateway.contracts.entities import (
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
from privacy_gateway.contracts.span import Lang, Source, Span

__all__ = [
    "ENTITY_CLASS",
    "LABEL_TYPES",
    "MASKED",
    "MUST_MASK",
    "PLACEHOLDER_LABEL",
    "ComponentStatus",
    "DatasetRecord",
    "DocType",
    "EntityClass",
    "EntityType",
    "ErrorDetail",
    "ErrorResponse",
    "GoldEntity",
    "HealthResponse",
    "HoldReason",
    "Lang",
    "Meta",
    "RedactRequest",
    "RedactResponse",
    "RedactedSpan",
    "RestoreRequest",
    "RestoreResponse",
    "RoundtripRequest",
    "RoundtripResponse",
    "Source",
    "Span",
    "Split",
    "System",
    "Task",
    "parse_placeholder",
    "placeholder",
]
