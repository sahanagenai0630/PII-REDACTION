"""Caller roles from the X-API-Key header (docs/project_brief.md hard rule 8).

Keys come from GATEWAY_API_KEYS in .env.secrets (never committed), formatted as
comma-separated `key:caller:role` entries, for example

    GATEWAY_API_KEYS=k3y-one:demo-ui:restore,k3y-two:eval:redact

Roles:
- anonymous (no key): may redact and run the round trip, never gets real values back
- redact: same as anonymous, but named in logs
- restore: may also call /restore and gets the restored text from /roundtrip

An unknown key is rejected outright (401) rather than treated as anonymous, so a
typo in a key fails loudly.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    ANONYMOUS = "anonymous"
    REDACT = "redact"
    RESTORE = "restore"


@dataclass(frozen=True)
class Caller:
    name: str
    role: Role

    @property
    def can_restore(self) -> bool:
        return self.role is Role.RESTORE


ANONYMOUS = Caller(name="anonymous", role=Role.ANONYMOUS)


class UnknownKeyError(Exception):
    """The X-API-Key header was present but matches no configured key."""


@dataclass(frozen=True)
class _Entry:
    key: str
    caller: Caller


class KeyRing:
    def __init__(self, entries: list[tuple[str, str, Role]]) -> None:
        for key, name, _ in entries:
            if len(key) < 16:
                raise ValueError(f"API key for caller {name!r} is shorter than 16 characters")
        self._entries = [_Entry(key, Caller(name, role)) for key, name, role in entries]

    @classmethod
    def parse(cls, spec: str) -> KeyRing:
        entries: list[tuple[str, str, Role]] = []
        for item in filter(None, (s.strip() for s in spec.split(","))):
            parts = item.split(":")
            if len(parts) != 3:
                raise ValueError("GATEWAY_API_KEYS entries must look like key:caller:role")
            key, name, role = parts
            entries.append((key, name, Role(role)))
        return cls(entries)

    def resolve(self, api_key: str | None) -> Caller:
        if not api_key:
            return ANONYMOUS
        found: Caller | None = None
        for e in self._entries:  # check every entry, constant time per comparison
            if hmac.compare_digest(e.key.encode(), api_key.encode()):
                found = e.caller
        if found is None:
            raise UnknownKeyError
        return found
