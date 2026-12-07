from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from privacy_gateway.contracts import (
    ErrorResponse,
    HealthResponse,
    HoldReason,
    RedactedSpan,
    RedactRequest,
    RedactResponse,
    RestoreResponse,
    RoundtripRequest,
    RoundtripResponse,
    System,
)
from privacy_gateway.contracts.api import MAX_TEXT_CHARS


def test_redact_request(letter: str) -> None:
    req = RedactRequest(text=letter, system="C")
    assert req.system is System.C
    assert "Rajesh" not in repr(req)


@pytest.mark.parametrize("system", ["A", "B", "C", "D", "BLLM"])
def test_all_systems_accepted(system: str) -> None:
    assert RedactRequest(text="x", system=system).system == system


@pytest.mark.parametrize(
    "kw", [{"text": ""}, {"system": "E"}, {"lang_hint": "nl"}, {"text": "x" * (MAX_TEXT_CHARS + 1)}]
)
def test_redact_request_rejects(kw: dict) -> None:
    base = {"text": "x", "system": "A"} | kw
    with pytest.raises(ValidationError):
        RedactRequest.model_validate(base)


def test_redact_response_with_spans_and_hold() -> None:
    resp = RedactResponse.model_validate(
        {
            "request_id": str(uuid.uuid4()),
            "redacted_text": "I am [NAME_1]",
            "spans": [
                {
                    "start": 5,
                    "end": 17,
                    "type": "NAME",
                    "text": "Rajesh Kumar",
                    "source": "model",
                    "score": 0.7,
                    "lang": "en",
                    "placeholder": "[NAME_1]",
                }
            ],
            "held": True,
            "hold_reasons": ["uncertain_band"],
        }
    )
    assert resp.hold_reasons == [HoldReason.UNCERTAIN_BAND]


def test_restore_response_lists() -> None:
    r = RestoreResponse(restored_text="Dear Rajesh Kumar", restored=["[NAME_1]"], invented=["[NAME_3]"])
    assert r.unrestored == [] and r.ambiguous == []
    assert "Rajesh" not in repr(r)


def test_roundtrip_without_restore_role_has_no_restored_text() -> None:
    req = RoundtripRequest(text="x", system="D", task="draft_reply")
    resp = RoundtripResponse(request_id=uuid.uuid4(), spans=[], redacted_text="x", held=False, llm_reply="ok")
    assert req.task == "draft_reply"
    assert resp.restored_text is None and resp.restore is None


def test_health_and_error_shapes() -> None:
    h = HealthResponse(status="degraded", detector="ok", model="ok", ollama="down", vault="ok", proxy="ok")
    assert h.ollama == "down"
    e = ErrorResponse.model_validate({"error": {"code": "invalid_request", "message": "text is empty"}})
    assert e.model_dump() == {"error": {"code": "invalid_request", "message": "text is empty"}}


def _span(**kw: object) -> dict:
    base: dict = {"start": 0, "end": 10, "type": "PAN", "text": "AKRPK4821M", "source": "rule", "score": 1.0}
    return base | {"lang": "en", "validated": True} | kw


def test_redacted_span_carries_its_placeholder() -> None:
    s = RedactedSpan.model_validate(_span(placeholder="[PAN_1]"))
    assert s.placeholder == "[PAN_1]"
    assert "AKRPK4821M" not in repr(s)


def test_redacted_span_uses_the_short_label() -> None:
    phone = _span(type="PHONE_IN", text="9845012763", validated=True, placeholder="[PHONE_2]")
    assert RedactedSpan.model_validate(phone).placeholder == "[PHONE_2]"
    with pytest.raises(ValidationError):
        RedactedSpan.model_validate(phone | {"placeholder": "[PHONE_IN_2]"})


@pytest.mark.parametrize("bad", [None, "[NAME_1]", "PAN_1", "[PAN_0]"])
def test_redacted_span_rejects_missing_or_wrong_placeholder(bad: str | None) -> None:
    with pytest.raises(ValidationError):
        RedactedSpan.model_validate(_span(placeholder=bad))


def test_never_masked_types_have_no_placeholder() -> None:
    org = _span(type="ORG", text="State Bank", source="model", score=0.9, validated=None)
    assert RedactedSpan.model_validate(org).placeholder is None
    with pytest.raises(ValidationError):
        RedactedSpan.model_validate(org | {"placeholder": "[ORG_1]"})
