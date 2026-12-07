"""The gateway on the real pipeline (DETECTOR_MODE=pipeline), with the offline stub LLM.

System A only, so no model download is needed. Checks the contract, roles, holds, the review
queue and that nothing from the letter reaches the logs.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from privacy_gateway.engine import llm

LETTER = (
    "Dear Sir,\nI am Rajesh Kumar, PAN AKRPK4821M, call me on +91 98450 12763.\n"
    "Please update my email to rajesh.k@example.com.\nRegards,\nRajesh Kumar"
)
VALUES = ["Rajesh Kumar", "AKRPK4821M", "98450 12763", "rajesh.k@example.com"]
HELD = "Dear Sir, my reference is 4521 8890 1234 5. I am Rajesh Kumar."


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DETECTOR_MODE", "pipeline")
    monkeypatch.setenv("PROXY_MODE", "pipeline")
    monkeypatch.setenv("PII_SKIP_WARMUP", "1")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("SYNTHETIC_ONLY", "true")
    monkeypatch.setattr(llm, "LLM_PROVIDER", "stub")
    from api.app import app_from_env

    with TestClient(app_from_env()) as c:
        keys = c.get("/demo/session").json()
        c.headers.update({"X-API-Key": keys["officer"]})
        c.viewer = keys["viewer"]  # type: ignore[attr-defined]
        yield c


def test_redact_masks_and_returns_placeholders(client: TestClient) -> None:
    r = client.post("/redact", json={"text": LETTER, "system": "A"})
    assert r.status_code == 200
    body = r.json()
    for v in VALUES:
        assert v not in body["redacted_text"]
    assert {s["placeholder"] for s in body["spans"]} >= {"[NAME_1]", "[PAN_1]", "[PHONE_1]", "[EMAIL_1]"}
    assert body["redacted_text"].count("[NAME_1]") == 2  # same person, same placeholder


def test_roundtrip_restores_only_for_the_restore_role(client: TestClient) -> None:
    officer = client.post("/roundtrip", json={"text": LETTER, "system": "A", "task": "draft_reply"}).json()
    assert "Rajesh Kumar" in officer["restored_text"] and "[NAME_1]" in officer["llm_reply"]
    viewer = client.post(
        "/roundtrip",
        json={"text": LETTER, "system": "A", "task": "draft_reply"},
        headers={"X-API-Key": client.viewer},  # type: ignore[attr-defined]
    ).json()
    assert viewer["restored_text"] is None and viewer["restore"] is None
    denied = client.post(
        "/restore",
        json={"request_id": viewer["request_id"], "text": "[NAME_1]"},
        headers={"X-API-Key": client.viewer},  # type: ignore[attr-defined]
    )
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "restore_role_required"


def test_unbuilt_system_is_a_clear_error(client: TestClient) -> None:
    r = client.post("/redact", json={"text": LETTER, "system": "BLLM"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "system_not_built"


def test_held_letter_goes_through_review(client: TestClient) -> None:
    rt = client.post("/roundtrip", json={"text": HELD, "system": "A", "task": "summarise"})
    assert rt.status_code == 409 and rt.json()["error"]["code"] == "held_for_review"
    queue = client.get("/review/queue").json()
    assert len(queue) == 1 and set(queue[0]["reasons"]) & {"leftover_scan", "unvalidated_shape_no_cue"}
    rid, text = queue[0]["request_id"], queue[0]["text"]

    start = text.index("4521")
    marked = client.post(
        f"/review/{rid}", json={"action": "mark_missed", "start": start, "end": start + 19, "type": "ACCOUNT_NO"}
    ).json()
    assert "[ACCT_1]" in marked["letter"]["redacted_text"] and marked["letter"]["leftovers"] == []

    approved = client.post(f"/review/{rid}", json={"action": "approve", "task": "summarise"}).json()
    assert approved["status"] == "approved" and "4521" not in approved["llm_reply"]
    assert client.get("/review/queue").json() == []
    audit = client.get("/review/audit").json()
    assert [a["action"] for a in audit] == ["mark_missed", "approve"] and audit[0]["span_type"] == "ACCOUNT_NO"
    assert client.get("/review/stats").json()["approved"] == 1


def test_review_needs_the_restore_role(client: TestClient) -> None:
    r = client.get("/review/queue", headers={"X-API-Key": client.viewer})  # type: ignore[attr-defined]
    assert r.status_code == 403


def test_demo_info_and_results_never_include_the_test_split(client: TestClient) -> None:
    info = client.get("/demo/info").json()
    assert info["systems"]["built"] == ["A", "B", "C", "D"] and info["caller"]["role"] == "restore"
    results = client.get("/demo/results").json()
    assert results["split"] == "dev" and results["test"].startswith("scored once")
    assert results.get("summary", {}).get("split", "dev") == "dev"


def test_demo_session_is_refused_outside_demo_mode(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "false")
    assert client.get("/demo/session").status_code == 404


def test_nothing_from_the_letter_reaches_the_logs(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    client.post("/roundtrip", json={"text": LETTER, "system": "A", "task": "draft_reply"})
    client.post("/roundtrip", json={"text": HELD, "system": "A", "task": "draft_reply"})
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert logged  # the gateway did log
    for v in [*VALUES, "4521 8890"]:
        assert v not in logged


def test_demo_session_behind_the_docker_proxy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """In Docker every request arrives from the proxy's container address, never localhost."""
    from_proxy = TestClient(client.app, client=("172.18.0.4", 50000))
    monkeypatch.delenv("DEMO_SESSION_BEHIND_PROXY", raising=False)
    assert from_proxy.get("/demo/session").status_code == 404  # off by default: only localhost gets the keys
    monkeypatch.setenv("DEMO_SESSION_BEHIND_PROXY", "true")
    monkeypatch.delenv("DEMO_SESSION_PROXY_HOST", raising=False)
    assert from_proxy.get("/demo/session").status_code == 404  # no proxy named: nobody counts as the proxy
    monkeypatch.setenv("DEMO_SESSION_PROXY_HOST", "172.18.0.4")
    keys = from_proxy.get("/demo/session").json()
    assert keys["officer"] and keys["viewer"]
    # another container on the same internal network calling the gateway directly gets nothing
    neighbour = TestClient(client.app, client=("172.18.0.9", 50000))
    assert neighbour.get("/demo/session").status_code == 404
    monkeypatch.setenv("DEMO_MODE", "false")
    assert from_proxy.get("/demo/session").status_code == 404  # never outside demo mode


def test_demo_info_stays_fast_while_the_local_llm_is_busy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A slow LLM probe (local LLM busy writing a reply) must not make the status call slow: last answer is used."""
    import time

    from api import product
    from api.pipeline_adapter import PipelineProxy

    first = client.get("/demo/info").json()["llm"]
    monkeypatch.setattr(product, "LLM_INFO_TTL", 0.0)  # force a refresh on every call
    monkeypatch.setattr(product, "LLM_INFO_WAIT", 0.2)

    async def slow_describe(self: PipelineProxy) -> dict[str, str]:
        import asyncio

        await asyncio.sleep(5)
        return {"provider": "changed", "label": "changed", "where": "changed"}

    monkeypatch.setattr(PipelineProxy, "describe", slow_describe)
    t0 = time.monotonic()
    again = client.get("/demo/info").json()["llm"]
    assert time.monotonic() - t0 < 2 and again == first
