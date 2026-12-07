"""safe_log: the only way request data reaches a log (docs/project_brief.md hard rule 4).

Logs carry request ids, entity types, placeholder names, counts and timings.
Never the original text, never a matched value, never vault contents.

The helper enforces that with an allow-list of field names. A field that is not
on the list is dropped (and counted in `dropped`), so a careless call such as
safe_log("redact", text=letter) cannot leak the letter. Values must be numbers,
booleans, None, UUIDs, enums, or lists of those; free strings are only accepted
for the few fields that can never hold personal data.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from enum import Enum
from typing import Any
from uuid import UUID

logger = logging.getLogger("pii")

# fields that may hold a free string: route names, codes, roles, caller ids, placeholder names
_STRING_FIELDS = frozenset({"event", "route", "method", "code", "role", "caller", "system", "task", "mode", "lang"})
# fields that may hold numbers, booleans, UUIDs, enums or lists of them
_OTHER_FIELDS = frozenset(
    {
        "request_id",
        "group_id_set",
        "status",
        "ms",
        "n_spans",
        "n_restored",
        "n_unrestored",
        "n_invented",
        "n_ambiguous",
        "n_hidden",
        "n_shown",
        "held",
        "hold_reasons",
        "entity_types",
        "placeholders",
        "chars",
    }
)
ALLOWED_FIELDS = _STRING_FIELDS | _OTHER_FIELDS

_PLACEHOLDER = re.compile(r"\[[A-Z]+(?:_[A-Z]+)*_[1-9][0-9]*\]")
_SHORT_ID = re.compile(r"[a-z][a-z0-9_./-]{0,63}")


def _clean(key: str, value: Any) -> Any:
    """Return a loggable value, or raise ValueError if it could carry personal data."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, str):
        if key == "placeholders" and _PLACEHOLDER.fullmatch(value):
            return value
        if key in _STRING_FIELDS and (_SHORT_ID.fullmatch(value) or value in {"A", "B", "C", "D", "BLLM"}):
            return value
        raise ValueError("free text is not loggable")
    if isinstance(value, Iterable):
        return [_clean(key, v) for v in value]
    raise ValueError("unsupported type")


def scrub(fields: dict[str, Any]) -> dict[str, Any]:
    """Keep only allow-listed fields with safe values. Exposed for tests."""
    out: dict[str, Any] = {}
    dropped = 0
    for key, value in fields.items():
        if key not in ALLOWED_FIELDS:
            dropped += 1
            continue
        try:
            out[key] = _clean(key, value)
        except ValueError:
            dropped += 1
    if dropped:
        out["dropped"] = dropped
    return out


def safe_log(event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log one JSON line with only safe fields. Unsafe fields are dropped, never printed."""
    record = scrub({"event": event, **fields})
    logger.log(level, json.dumps(record, sort_keys=True))
