"""What the gateway needs from the services behind it.

The gateway holds no model code (docs/project_brief.md section 4). It talks to the
`detector` service (detection, tokenising, vault, restore) and the `llm-proxy`
service through these interfaces. Today both are stubs (api/stub.py); HTTP
clients for the real services replace them once the pipeline exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from privacy_gateway.contracts import ComponentStatus, RedactRequest, RedactResponse, RestoreResponse, Task


class UnknownRequestError(Exception):
    """No placeholder map for this request id (never existed, or expired after 24h)."""


class DetectorPort(Protocol):
    async def redact(self, req: RedactRequest) -> RedactResponse: ...

    async def restore(self, request_id: UUID, text: str) -> RestoreResponse:
        """Raises UnknownRequestError when the request id has no map."""
        ...

    async def health(self) -> dict[str, ComponentStatus]:
        """Keys: detector, model, ollama, vault."""
        ...


class ProxyPort(Protocol):
    async def complete(self, request_id: UUID, redacted_text: str, task: Task) -> str: ...

    async def health(self) -> ComponentStatus: ...


@dataclass(frozen=True)
class RestoreAuditRow:
    """One row of restore_audit (docs/project_brief.md 6.5). Counts only, never values."""

    request_id: UUID
    caller: str
    role: str
    n_restored: int
    n_unrestored: int
    n_invented: int
    n_ambiguous: int


class AuditPort(Protocol):
    async def restore(self, row: RestoreAuditRow) -> None: ...
