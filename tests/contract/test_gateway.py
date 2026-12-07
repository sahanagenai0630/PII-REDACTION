"""Gateway contract tests on the stub pipeline. Every value is synthetic."""

from __future__ import annotations

import json
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from api.app import app_from_env, create_app
from api.auth import KeyRing, Role
from api.safe_log import scrub
from api.stub import MemoryAudit, StubDetector, StubProxy
from privacy_gateway.contracts import HealthResponse, RedactResponse, RestoreResponse, RoundtripResponse

RESTORE_KEY = "test-restore-key-0001"
REDACT_KEY = "test-redact-key-00001"
SECRETS = ("AKRPK4821M", "98450 12763", "Rajesh", "7394 2618 0533")


@pytest.fixture
def audit() -> MemoryAudit:
    return MemoryAudit()


@pytest.fixture
def client(audit: MemoryAudit) -> TestClient:
    keys = KeyRing([(RESTORE_KEY, "demo-ui", Role.RESTORE), (REDACT_KEY, "eval", Role.REDACT)])
    return TestClient(create_app(StubDetector(), StubProxy(), audit, keys), raise_server_exceptions=False)


def _no_secrets(body: str) -> None:
    for s in SECRETS:
        assert s not in body


def _redact(client: TestClient, text: str, **kw: object) -> RedactResponse:
    r = client.post("/redact", json={"text": text, "system": "C", **kw})
    assert r.status_code == 200, r.text
    return RedactResponse.model_validate(r.json())


# ---- /redact ------------------------------------------------------------------------------


def test_redact_matches_contract(client: TestClient, letter: str) -> None:
    resp = _redact(client, letter)
    by_type = {s.type: s for s in resp.spans}
    assert by_type["PAN"].placeholder == "[PAN_1]" and by_type["PAN"].validated is True
    assert by_type["PHONE_IN"].placeholder == "[PHONE_1]"
    assert "[PAN_1]" in resp.redacted_text and "[PHONE_1]" in resp.redacted_text
    assert "AKRPK4821M" not in resp.redacted_text and "98450 12763" not in resp.redacted_text
    for s in resp.spans:
        assert s.matches(letter)  # offsets point at the original text


def test_same_value_same_placeholder(client: TestClient) -> None:
    resp = _redact(client, "PAN AKRPK4821M, again akrpk4821m? no: AKRPK4821M and BQWPS1234K")
    tokens = [s.placeholder for s in resp.spans]
    assert tokens == ["[PAN_1]", "[PAN_1]", "[PAN_2]"]


def test_brief_example_pan_masked_unvalidated(client: TestClient) -> None:
    resp = _redact(client, "My PAN is ABCDE1234F.")
    (span,) = resp.spans
    assert span.type == "PAN" and span.validated is False
    assert resp.redacted_text == "My PAN is [PAN_1]."


def test_group_numbering_runs_across_letters(client: TestClient) -> None:
    a = _redact(client, "PAN AKRPK4821M", group_id="g1")
    b = _redact(client, "PAN BQWPS1234K and AKRPK4821M", group_id="g1")
    c = _redact(client, "PAN BQWPS1234K", group_id="g2")
    assert [s.placeholder for s in a.spans] == ["[PAN_1]"]
    assert [s.placeholder for s in b.spans] == ["[PAN_2]", "[PAN_1]"]
    assert [s.placeholder for s in c.spans] == ["[PAN_1]"]  # a different group starts again


def test_code_point_offsets_with_emoji_and_devanagari(client: TestClient) -> None:
    text = "🙏 नमस्ते, mera number +91 98450 12763 hai"
    resp = _redact(client, text, lang_hint="hi-Latn")
    (span,) = resp.spans
    assert text[span.start : span.end] == "+91 98450 12763"
    assert span.lang == "hi-Latn"


# ---- /restore -----------------------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": REDACT_KEY}])
def test_restore_needs_the_restore_role(client: TestClient, letter: str, headers: dict, audit: MemoryAudit) -> None:
    rid = _redact(client, letter).request_id
    r = client.post("/restore", json={"request_id": str(rid), "text": "[PAN_1]"}, headers=headers)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "restore_role_required"
    assert audit.rows == []


def test_unknown_key_is_rejected(client: TestClient) -> None:
    r = client.post("/restore", json={"request_id": str(uuid.uuid4()), "text": "x"}, headers={"X-API-Key": "nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unknown_api_key"


def test_restore_puts_values_back_and_flags(client: TestClient, letter: str, audit: MemoryAudit) -> None:
    rid = _redact(client, letter).request_id
    reply = "Dear customer, we will call [PHONE_1] about [PAN_1]. Also [NAME_9] and [NAME] and [PHONE_1]."
    r = client.post("/restore", json={"request_id": str(rid), "text": reply}, headers={"X-API-Key": RESTORE_KEY})
    assert r.status_code == 200
    out = RestoreResponse.model_validate(r.json())
    assert "+91 98450 12763" in out.restored_text and "AKRPK4821M" in out.restored_text
    assert out.restored == ["[PHONE_1]", "[PAN_1]"]
    assert out.invented == ["[NAME_9]"]  # not in this request's map: flagged, left as is
    assert out.ambiguous == ["[NAME]"]
    assert "[NAME_9]" in out.restored_text
    (row,) = audit.rows
    assert (row.request_id, row.caller, row.role) == (rid, "demo-ui", "restore")
    assert (row.n_restored, row.n_invented, row.n_ambiguous) == (2, 1, 1)


def test_restore_unknown_request(client: TestClient) -> None:
    body = {"request_id": str(uuid.uuid4()), "text": "[PAN_1]"}
    r = client.post("/restore", json=body, headers={"X-API-Key": RESTORE_KEY})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_request"


def test_placeholders_do_not_cross_requests(client: TestClient) -> None:
    first = _redact(client, "PAN AKRPK4821M").request_id
    second = _redact(client, "PAN BQWPS1234K").request_id
    r = client.post("/restore", json={"request_id": str(second), "text": "[PAN_1]"}, headers={"X-API-Key": RESTORE_KEY})
    assert r.json()["restored_text"] == "BQWPS1234K"
    assert first != second


# ---- /roundtrip ---------------------------------------------------------------------------


def test_roundtrip_without_role_gets_no_real_values(client: TestClient, letter: str, audit: MemoryAudit) -> None:
    r = client.post("/roundtrip", json={"text": letter, "system": "D", "task": "draft_reply"})
    assert r.status_code == 200
    out = RoundtripResponse.model_validate(r.json())
    assert out.restored_text is None and out.restore is None
    assert "[PHONE_1]" in out.llm_reply
    for value in ("AKRPK4821M", "98450 12763"):  # what the stub masks never reaches the LLM or the caller
        assert value not in out.llm_reply + out.redacted_text
    assert audit.rows == []


def test_roundtrip_with_restore_role(client: TestClient, letter: str, audit: MemoryAudit) -> None:
    body = {"text": letter, "system": "C", "task": "draft_reply"}
    r = client.post("/roundtrip", json=body, headers={"X-API-Key": RESTORE_KEY})
    out = RoundtripResponse.model_validate(r.json())
    assert out.restored_text is not None and "+91 98450 12763" in out.restored_text
    assert out.restore is not None and out.restore.invented == []
    assert len(audit.rows) == 1


@pytest.mark.parametrize("task", ["summarise", "classify_intent", "draft_reply"])
def test_roundtrip_tasks(client: TestClient, letter: str, task: str) -> None:
    r = client.post("/roundtrip", json={"text": letter, "system": "A", "task": task})
    assert r.status_code == 200 and r.json()["llm_reply"]


# ---- errors never echo the input ----------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"system": "E"},
        {"system": "C", "lang_hint": "nl"},
        {"system": "C", "surprise": "AKRPK4821M"},
        {"system": "C", "text": "Rajesh Kumar AKRPK4821M " * 3000},
    ],
)
def test_validation_errors_never_echo_input(client: TestClient, letter: str, body: dict) -> None:
    r = client.post("/redact", json={"text": letter} | body)
    assert r.status_code == 422
    assert set(r.json()) == {"error"} and r.json()["error"]["code"] == "invalid_request"
    _no_secrets(r.text)


def test_malformed_json_never_echoed(client: TestClient) -> None:
    raw = '{"text": "Rajesh Kumar, PAN AKRPK4821M", "system": '
    r = client.post("/redact", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    _no_secrets(r.text)


def test_unknown_route_and_method_use_error_shape(client: TestClient) -> None:
    assert client.get("/nope").json()["error"]["code"] == "not_found"
    assert client.get("/redact").json()["error"]["code"] == "method_not_allowed"


def test_internal_errors_hide_details(letter: str) -> None:
    class Broken(StubDetector):
        async def redact(self, req):  # type: ignore[no-untyped-def]
            raise RuntimeError(req.text)  # a careless error message that contains the letter

    app = create_app(Broken(), StubProxy(), MemoryAudit(), KeyRing([]))
    r = TestClient(app, raise_server_exceptions=False).post("/redact", json={"text": letter, "system": "A"})
    assert r.status_code == 500 and r.json() == {"error": {"code": "internal_error", "message": "internal error"}}


# ---- health and config --------------------------------------------------------------------


def test_health_reports_the_stub_honestly(client: TestClient) -> None:
    h = HealthResponse.model_validate(client.get("/health").json())
    assert h.detector == "degraded" and h.model == "down" and h.ollama == "down"
    assert h.status == "down"  # worst component wins


def test_only_stub_modes_exist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DETECTOR_MODE", "http")
    with pytest.raises(RuntimeError):
        app_from_env()


@pytest.mark.parametrize("spec", ["short:ui:restore", "a-long-enough-key-1:ui", "a-long-enough-key-1:ui:admin"])
def test_bad_key_config_fails_loudly(spec: str) -> None:
    with pytest.raises(ValueError):
        KeyRing.parse(spec)


# ---- logging ------------------------------------------------------------------------------


def test_logs_never_carry_values(client: TestClient, letter: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="pii")
    client.post("/redact", json={"text": letter, "system": "C"})
    client.post(
        "/roundtrip", json={"text": letter, "system": "C", "task": "draft_reply"}, headers={"X-API-Key": RESTORE_KEY}
    )
    client.post("/redact", json={"text": letter, "system": "Z"})
    assert caplog.records
    for rec in caplog.records:
        _no_secrets(rec.getMessage())
        json.loads(rec.getMessage())  # every line is structured


@pytest.mark.parametrize(
    "fields",
    [
        {"text": "Rajesh Kumar"},
        {"placeholders": ["AKRPK4821M"]},
        {"code": "AKRPK4821M"},
        {"caller": "Rajesh Kumar"},
        {"entity_types": [{"value": "AKRPK4821M"}]},
    ],
)
def test_scrub_drops_unsafe_fields(fields: dict) -> None:
    out = scrub(fields)
    assert out == {"dropped": 1}


def test_scrub_keeps_safe_fields() -> None:
    rid = uuid.uuid4()
    out = scrub({"request_id": rid, "placeholders": ["[PAN_1]"], "n_spans": 3, "caller": "demo-ui", "system": "C"})
    assert out == {
        "request_id": str(rid),
        "placeholders": ["[PAN_1]"],
        "n_spans": 3,
        "caller": "demo-ui",
        "system": "C",
    }
