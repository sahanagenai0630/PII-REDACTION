"""/v2 API on the offline AI and rules-only detection: shapes, roles, batch, documents, terms, error hygiene."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.auth import KeyRing, Role
from api.mvp_router import build_mvp_router
from api.stub import MemoryAudit, StubDetector, StubProxy
from datagen.simple_pdf import simple_pdf
from mvp.terms import TermStore
from privacy_gateway.engine.vault import Vault

OFFICER_KEY = "mvp-officer-key-0001"
VIEWER_KEY = "mvp-viewer-key-00001"
OFFICER = {"X-API-Key": OFFICER_KEY}
VIEWER = {"X-API-Key": VIEWER_KEY}
TEXT = "My SSN is 219-09-9999 and the agent was rude. I want a refund now or I'll leave."


async def _describe() -> dict[str, Any]:
    return {"provider": "stub", "label": "offline"}


@pytest.fixture
def client(store: TermStore) -> TestClient:
    keys = KeyRing([(OFFICER_KEY, "officer", Role.RESTORE), (VIEWER_KEY, "viewer", Role.REDACT)])
    app = create_app(StubDetector(), StubProxy(), MemoryAudit(), keys)
    app.include_router(build_mvp_router(Vault(), _describe, store, use_model=False))
    return TestClient(app, raise_server_exceptions=False)


def test_info(client: TestClient) -> None:
    r = client.get("/v2/info", headers=VIEWER).json()
    assert "sentiment" in r["tasks"] and r["caller"] == {"name": "viewer", "can_restore": False}


def test_analyse_viewer_and_officer(client: TestClient) -> None:
    v = client.post("/v2/analyse", json={"text": TEXT, "task": "sentiment"}, headers=VIEWER).json()
    assert v["status"] == "done" and "restored_reply" not in v
    assert "219-09-9999" not in v["masked_text"]
    o = client.post("/v2/analyse", json={"text": TEXT, "task": "sentiment"}, headers=OFFICER).json()
    assert "restored_reply" in o
    audit = client.get("/v2/audit", headers=OFFICER).json()
    assert audit[0]["caller"] == "officer"
    assert "219-09-9999" not in str(audit)


@pytest.mark.parametrize(
    ("method", "path", "kw"),
    [
        ("get", "/v2/held", {}),
        ("post", "/v2/held/abc", {"json": {"approve": True}}),
        ("get", "/v2/audit", {}),
        ("put", "/v2/terms", {"json": {"categories": []}}),
        ("post", "/v2/terms/category", {"json": {"name": "X", "terms": ["abc"]}}),
        ("delete", "/v2/terms/Employee ID", {}),
    ],
)
def test_restore_role_required(client: TestClient, method: str, path: str, kw: dict[str, Any]) -> None:
    r = getattr(client, method)(path, headers=VIEWER, **kw)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "restore_role_required"


def test_held_queue_release(client: TestClient) -> None:
    held = client.post("/v2/analyse", json={"text": "Ref 99887766554433, very unhappy."}, headers=VIEWER).json()
    assert held["status"] == "held"
    queue = client.get("/v2/held", headers=OFFICER).json()
    assert [q["request_id"] for q in queue] == [held["request_id"]]
    out = client.post(f"/v2/held/{held['request_id']}", json={"approve": True}, headers=OFFICER).json()
    assert out["status"] == "done"
    assert client.post(f"/v2/held/{held['request_id']}", json={"approve": True}, headers=OFFICER).status_code == 404


def test_held_release_with_reviewer_edits(client: TestClient) -> None:
    text = "Ref 99887766554433, very unhappy with Tyler."
    held = client.post("/v2/analyse", json={"text": text, "task": "draft_email"}, headers=VIEWER).json()
    assert held["status"] == "held"
    queue = client.get("/v2/held", headers=OFFICER).json()
    assert queue[0]["text"] == text and "spans" in queue[0]
    ref, tyler = text.index("998"), text.index("Tyler")
    bad = client.post(
        f"/v2/held/{held['request_id']}",
        json={"approve": True, "hide": [{"start": ref, "end": ref + 14, "type": "PAN"}]},
        headers=OFFICER,
    )
    assert bad.status_code == 422  # reviewers add only plain kinds of detail
    out = client.post(
        f"/v2/held/{held['request_id']}",
        json={
            "approve": True,
            "hide": [
                {"start": ref, "end": ref + 14, "type": "ACCOUNT_NO"},
                {"start": tyler, "end": tyler + 5, "type": "NAME"},
            ],
        },
        headers=OFFICER,
    ).json()
    assert out["status"] == "done"
    assert "99887766554433" not in out["masked_text"] and "Tyler" not in out["masked_text"]


def test_extension_zip(client: TestClient) -> None:
    import io
    import zipfile

    r = client.get("/v2/extension.zip")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "privacy-gateway-extension/manifest.json" in names
    assert "privacy-gateway-extension/content.js" in names


def test_validation_error_never_echoes_text(client: TestClient) -> None:
    r = client.post("/v2/analyse", json={"text": "SSN 219-09-9999", "task": "nope"}, headers=VIEWER)
    assert r.status_code == 422 and "219-09-9999" not in r.text


def test_documents_upload_ask_download(client: TestClient) -> None:
    pdf = simple_pdf(["Claim by rebecca.stone@example.com, SSN 219-09-9999.", "Page two, (415) 555-0134."])
    up = client.post("/v2/documents", files={"file": ("claim.pdf", pdf, "application/pdf")}, headers=VIEWER).json()
    assert len(up["pages"]) == 2
    rid = up["request_id"]
    ask = client.post(f"/v2/documents/{rid}/ask", json={"task": "summarise"}, headers=VIEWER).json()
    assert ask["status"] == "done"
    txt = client.get(f"/v2/documents/{rid}/download?format=txt", headers=VIEWER)
    assert "[EMAIL_1]" in txt.text and "219-09-9999" not in txt.text
    docx = client.get(f"/v2/documents/{rid}/download?format=docx", headers=VIEWER)
    assert docx.content[:2] == b"PK"


def test_unreadable_document(client: TestClient) -> None:
    r = client.post(
        "/v2/documents", files={"file": ("x.pdf", b"not a pdf 219-09-9999", "application/pdf")}, headers=VIEWER
    )
    assert r.status_code == 422 and "219-09-9999" not in r.text


def _wait(client: TestClient, job_id: str, headers: dict[str, str]) -> dict[str, Any]:
    for _ in range(200):
        j = client.get(f"/v2/batch/{job_id}", headers=headers).json()
        if j["status"] in ("done", "cancelled"):
            return j
        time.sleep(0.02)
    raise AssertionError("batch did not finish")


def test_batch_csv_summary_and_masked_export(client: TestClient) -> None:
    csv = (
        "id,review\n"
        "1,Great service and friendly staff thank you\n"
        '2,"The delivery was late, call me on (415) 555-0134. I want a refund now or I\'ll leave."\n'
        "3,Please update my address.\n"
    )
    job = client.post(
        "/v2/batch", files={"file": ("r.csv", csv, "text/csv")}, data={"mode": "fast"}, headers=VIEWER
    ).json()
    assert job["total"] == 3
    j = _wait(client, job["id"], VIEWER)
    s = j["summary"]
    assert s["analysed"] == 3
    assert s["overall"].get("positive") == 1 and s["overall"].get("negative") == 1
    assert s["urgent_rows"] == [2]
    assert all("restored_summary" not in r for r in j["rows"])
    out = client.get(f"/v2/batch/{job['id']}/export", headers=VIEWER).text
    assert "555-0134" not in out and "[PHONE_1]" in out


def test_batch_json_and_unknown_job(client: TestClient) -> None:
    job = client.post("/v2/batch/texts", json={"texts": ["good", "bad"], "mode": "fast"}, headers=VIEWER).json()
    assert _wait(client, job["id"], VIEWER)["summary"]["rows"] == 2
    assert client.get("/v2/batch/nope", headers=VIEWER).status_code == 404


def test_terms_edit_upload_and_test(client: TestClient) -> None:
    r = client.post("/v2/terms/category", json={"name": "Plans", "terms": ["Gold Saver"]}, headers=OFFICER)
    assert r.status_code == 200
    up = client.post(
        "/v2/terms/upload",
        files={"file": ("t.csv", "category,term\nPlans,Silver Saver\nCodes,ZX Alpha\n", "text/csv")},
        headers=OFFICER,
    ).json()
    assert up["added"] == 2
    t = client.post(
        "/v2/terms/test", json={"text": "My Gold Saver and Silver Saver and ZX Alpha"}, headers=VIEWER
    ).json()
    assert t["hits"] == {"Plans": 2, "Codes": 1}
    bad = client.post("/v2/terms/category", json={"name": "Bad", "patterns": ["(a+)+$"]}, headers=OFFICER)
    assert bad.status_code == 422
    a = client.post("/v2/analyse", json={"text": "I hate my Gold Saver plan.", "task": "redact_only"}, headers=VIEWER)
    assert "[TERM_1]" in a.json()["masked_text"]


def test_follow_up_route(client: TestClient) -> None:
    first = client.post("/v2/analyse", json={"text": TEXT, "task": "summarise"}, headers=OFFICER).json()
    assert first["status"] == "done"
    r = client.post(
        f"/v2/followup/{first['request_id']}", json={"question": "What does 219-09-9999 refer to?"}, headers=OFFICER
    )
    assert r.status_code == 200
    body = r.json()
    assert "219-09-9999" not in body["masked_question"]
    missing = client.post("/v2/followup/00000000-0000-0000-0000-000000000000", json={"question": "Hi"}, headers=VIEWER)
    assert missing.status_code == 404 and "Hi" not in missing.text
    empty = client.post(f"/v2/followup/{first['request_id']}", json={"question": ""}, headers=VIEWER)
    assert empty.status_code == 422


def test_conversation_route_keeps_numbering(client: TestClient) -> None:
    one = client.post(
        "/v2/analyse",
        json={"text": "Write to rebecca.stone@example.com.", "task": "redact_only", "conversation": "new"},
        headers=OFFICER,
    ).json()
    two = client.post(
        "/v2/analyse",
        json={
            "text": "And tom.reed@example.com, then rebecca.stone@example.com.",
            "task": "redact_only",
            "conversation": one["request_id"],
        },
        headers=OFFICER,
    ).json()
    assert two["request_id"] == one["request_id"]
    assert two["masked_text"] == "And [EMAIL_2], then [EMAIL_1]."
    long_id = client.post(
        "/v2/analyse", json={"text": "Hi", "task": "redact_only", "conversation": "x" * 65}, headers=OFFICER
    )
    assert long_id.status_code == 422
