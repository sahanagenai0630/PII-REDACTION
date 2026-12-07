"""Shared test setup."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from privacy_gateway.engine import llm


@pytest.fixture(autouse=True)
def _fresh_llm_choice() -> Iterator[None]:
    """The LLM provider choice is cached for 20 s in the app; every test starts without it."""
    llm._CHOICE = None
    llm._LAST_OLLAMA = None
    yield
    llm._CHOICE = None
    llm._LAST_OLLAMA = None
