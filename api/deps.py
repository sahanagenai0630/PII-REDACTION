"""Shared gateway pieces: the one error type and the caller dependency (X-API-Key -> role)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request

from api.auth import Caller, KeyRing, UnknownKeyError


class ApiError(Exception):
    """Rendered as {"error": {"code", "message"}}; the message never contains input text."""

    def __init__(self, status: int, code: str, message: str) -> None:
        self.status, self.code, self.message = status, code, message


def _caller(request: Request, x_api_key: Annotated[str | None, Header()] = None) -> Caller:
    keys: KeyRing = request.app.state.keys
    try:
        return keys.resolve(x_api_key)
    except UnknownKeyError:
        raise ApiError(401, "unknown_api_key", "the X-API-Key header matches no known caller") from None


CallerDep = Annotated[Caller, Depends(_caller)]
