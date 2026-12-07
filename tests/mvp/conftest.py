"""Shared setup for the MVP tests: offline AI (stub), rules-only detection, a throwaway custom-terms file.

Every value in these tests is synthetic (generated or made-up test vectors).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mvp.service import Caller, MvpService
from mvp.terms import TermStore
from privacy_gateway.engine import llm
from privacy_gateway.engine.vault import Vault


@pytest.fixture(autouse=True)
def _offline_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test may reach a real LLM: the provider is the labelled offline stub."""
    monkeypatch.setattr(llm, "LLM_PROVIDER", "stub")


@pytest.fixture
def store(tmp_path: Path) -> TermStore:
    return TermStore(path=tmp_path / "custom_terms.yaml")


@pytest.fixture
def service(store: TermStore) -> MvpService:
    return MvpService(Vault(), store, use_model=False)


OFFICER = Caller("officer", True)
VIEWER = Caller("viewer", False)
