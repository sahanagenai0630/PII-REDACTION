"""API round trip with the rules system and the offline LLM stub (no model, no network)."""

from __future__ import annotations

import os

os.environ["PII_SKIP_WARMUP"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)
LETTER = "Dear Sir,\nI am Rajesh Kumar, PAN AKRPK4821M, phone +91 98450 12763.\nRegards,\nRajesh Kumar"


def test_redact_then_restore():
    r = client.post("/api/redact", json={"text": LETTER, "system": "A", "lang": "en"}).json()
    assert "AKRPK4821M" not in r["redacted_text"]
    assert "[PAN_1]" in r["redacted_text"]
    back = client.post("/api/restore", json={"request_id": r["request_id"], "text": "Hi [NAME_1], PAN [PAN_1]"}).json()
    assert back["restored_text"] == "Hi Rajesh Kumar, PAN AKRPK4821M"


def test_roundtrip_stub_never_sends_raw_values():
    r = client.post("/api/roundtrip", json={"text": LETTER, "system": "A", "lang": "en", "stub": True}).json()
    assert r["blocked"] is False
    for value in ("AKRPK4821M", "Rajesh Kumar", "98450"):
        assert value not in r["redacted_text"]
        assert value not in r["llm_reply"]
    assert "Rajesh Kumar" in r["restored_text"]


def test_validation_error_does_not_echo_text():
    r = client.post("/api/redact", json={"text": "PAN AKRPK4821M", "system": "Z"})
    assert r.status_code == 422
    assert "AKRPK4821M" not in r.text
