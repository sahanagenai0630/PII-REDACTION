"""Nothing in the detection path may open a connection off this machine.

Every socket connect is intercepted; only loopback (the local Ollama / llama.cpp server) is allowed.
The rules detector, tokeniser, vault, egress guard, LLM stub and restorer all run under the trap.
"""

from __future__ import annotations

import ipaddress
import socket

import pytest

from privacy_gateway.engine import llm
from privacy_gateway.engine.detect import detect
from privacy_gateway.engine.tokenise import redact, restore
from privacy_gateway.engine.vault import Vault

LETTER = (
    "Dear Sir,\nI am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 3588 1399 8697, IBAN DE89 3704 0044 0532 0130 00.\n"
    "Call me on +91 98450 12763 or rajesh.k@example.com.\nRegards,\nRajesh Kumar"
)


@pytest.fixture
def no_outbound(monkeypatch):
    attempts: list[str] = []
    real_connect = socket.socket.connect

    def guarded(self, address):  # type: ignore[no-untyped-def]
        host = address[0] if isinstance(address, tuple) else str(address)
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if not loopback:
            attempts.append(host)
            raise ConnectionRefusedError(f"egress blocked in test: {host}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "create_connection", lambda addr, *a, **k: guarded(socket.socket(), addr))
    return attempts


def test_full_redacted_path_stays_on_this_machine(no_outbound):
    spans, _ = detect(LETTER, "A", "en")
    red = redact(LETTER, spans)
    for value in ("AKRPK4821M", "3588 1399 8697", "98450 12763", "rajesh.k@example.com"):
        assert value not in red.redacted_text
    vault = Vault()
    rid = vault.put(red.mapping)
    reply, provider = llm.complete("draft_reply", red.redacted_text, provider="stub")
    assert provider.startswith("stub")
    back = restore(reply, vault.get(rid) or {})
    assert "Rajesh Kumar" in back.restored_text
    assert no_outbound == []


def test_raw_letter_never_reaches_any_provider(no_outbound):
    # the egress guard refuses before any provider is contacted, whichever provider is chosen
    for provider in ("stub", "ollama", "llamacpp", "gemini"):
        with pytest.raises(llm.EgressBlocked):
            llm.complete("draft_reply", LETTER, provider=provider)
    assert no_outbound == []


def test_gemini_refused_without_synthetic_flag(monkeypatch, no_outbound):
    monkeypatch.delenv("SYNTHETIC_ONLY", raising=False)
    with pytest.raises(llm.SyntheticOnlyRequired):
        llm.complete("draft_reply", "Dear [NAME_1], thanks.", provider="gemini")
    assert no_outbound == []
