"""One MVP request end to end on the offline AI: done, held, released, rejected, blocked, roles, documents."""

from __future__ import annotations

import pytest

from mvp import service as svc_mod
from mvp.detect import MvpDetection
from privacy_gateway.contracts.entities import EntityType
from mvp.service import MvpService, ReviewEdits, apply_edits
from mvp.tasks import MvpTask
from tests.mvp.conftest import OFFICER, VIEWER

COMPLAINT = (
    "Hello, my SSN is 219-09-9999 and my card ending 4521 was charged twice for the blender. "
    "Call me on (415) 555-0134 or write to rebecca.stone@example.com. "
    "The staff were rude and I want a refund now or I'll leave."
)
SECRETS = ("219-09-9999", "4521", "555-0134", "rebecca.stone@example.com")


def _ids(out: dict) -> dict[str, str]:  # type: ignore[type-arg]
    return {c["id"]: c["status"] for c in out["trust"]["checks"]}


def test_sentiment_done_for_officer_with_restore(service: MvpService) -> None:
    audit: list[tuple] = []  # type: ignore[type-arg]
    service.audit = lambda *a: audit.append(a)
    out = service.analyse(COMPLAINT, MvpTask.SENTIMENT, OFFICER)
    assert out["status"] == "done"
    for s in SECRETS:
        assert s not in out["masked_text"]
        assert s not in out["ai_reply"]
    assert out["result"]["overall"] == "negative"
    assert out["result"]["urgency"] == "high"
    checks = _ids(out)
    for must in (
        "input",
        "coverage",
        "layers",
        "confidence",
        "leftover",
        "egress",
        "ai",
        "format",
        "grounding",
        "second_opinion",
        "made_up",
        "placeholders",
        "restore",
    ):
        assert must in checks
    assert checks["egress"] == "pass"
    assert "restored_reply" in out
    assert len(audit) == 1 and audit[0][1] == "officer"


def test_viewer_never_gets_real_values(service: MvpService) -> None:
    out = service.analyse(COMPLAINT, MvpTask.SENTIMENT, VIEWER)
    assert out["status"] == "done"
    assert "restored_reply" not in out and "restored_result" not in out
    # spans echo the caller's own input (as the POC contract does); nothing else may carry a value
    body = str({k: v for k, v in out.items() if k != "spans"})
    for s in ("219-09-9999", "rebecca.stone@example.com", "(415) 555-0134"):
        assert s not in body


def test_question_is_masked_with_the_same_numbering(service: MvpService) -> None:
    out = service.analyse(COMPLAINT, MvpTask.ASK, OFFICER, question="Was rebecca.stone@example.com charged twice?")
    assert out["masked_question"] == "Was [EMAIL_1] charged twice?"


def test_uncertain_number_is_held_then_released(service: MvpService) -> None:
    text = "My reference is 99887766554433 and I am unhappy with the service."
    out = service.analyse(text, MvpTask.SENTIMENT, VIEWER)
    assert out["status"] == "held"
    assert "ai_reply" not in out
    assert [p.request_id for p in service.pending.held()] == [out["request_id"]]
    released = service.release(out["request_id"], OFFICER, approve=True)
    assert released["status"] == "done"
    assert _ids(released)["review"] == "pass"
    assert service.pending.held() == []
    with pytest.raises(KeyError):
        service.release(out["request_id"], OFFICER, approve=True)  # only once


def test_reviewer_hides_more_and_shows_one_before_release(service: MvpService) -> None:
    text = "My reference is 99887766554433 and Tyler at the counter was rude. I am Rohan Mehta."
    out = service.analyse(text, MvpTask.DRAFT_EMAIL, VIEWER)
    assert out["status"] == "held"
    ref = text.index("99887766554433")
    tyler = text.index("Tyler")
    found = {(s["start"], s["end"]) for s in out["spans"]}
    name = text.index("Rohan Mehta")
    assert (name, name + len("Rohan Mehta")) in found
    edits = ReviewEdits(
        hide=[(ref, ref + 14, EntityType.ACCOUNT_NO), (tyler, tyler + 5, EntityType.NAME)],
        show=[(name, name + len("Rohan Mehta"))],
    )
    released = service.release(out["request_id"], OFFICER, approve=True, edits=edits)
    assert released["status"] == "done"
    sent = released["masked_text"]
    assert "99887766554433" not in sent and "Tyler" not in sent
    assert "Rohan Mehta" in sent  # shown by the reviewer's decision
    assert "hid 2 more and showed 1" in next(c["detail"] for c in released["trust"]["checks"] if c["id"] == "review")


def test_reviewer_hide_overlapping_found_detail_keeps_it_hidden(service: MvpService) -> None:
    text = "Ref 99887766554433, call me on (415) 555-0134, very unhappy."
    det = svc_mod.detect_mvp(text, None, system="C", store=service.store, use_model=False)
    phone = text.index("(415)")
    # the reviewer marks only part of the phone: the union stays hidden, nothing found becomes visible
    edited = apply_edits(det, text, ReviewEdits(hide=[(phone + 1, phone + 4, EntityType.CUSTOM)]))
    covered = [(s.start, s.end) for s in edited.spans]
    assert any(a <= phone and b >= phone + len("(415) 555-0134") for a, b in covered)
    assert len(edited.spans) == len(edited.categories) == len(edited.layers)
    assert [s.start for s in edited.spans] == sorted(s.start for s in edited.spans)


def test_rejected_request_is_never_sent(service: MvpService) -> None:
    out = service.analyse("Ref 99887766554433, unhappy.", MvpTask.SENTIMENT, VIEWER)
    assert service.release(out["request_id"], OFFICER, approve=False)["status"] == "rejected"
    assert service.pending.held() == []


def test_final_check_blocks_when_detection_misses(service: MvpService, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = MvpDetection(spans=[], categories=[], layers=[], layer_counts={}, lang="en")
    monkeypatch.setattr(svc_mod, "detect_mvp", lambda *a, **k: empty)
    called: list[str] = []
    monkeypatch.setattr(svc_mod.llm, "chat", lambda *a, **k: called.append("x") or ("", "stub"))
    out = service.analyse("PAN AKRPK4821M, please help.", MvpTask.SUMMARISE, OFFICER, force_send=True)
    assert out["status"] == "blocked"
    assert _ids(out)["egress"] == "fail"
    assert called == []  # nothing reached the AI


def test_redact_only_sends_nothing(service: MvpService, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc_mod.llm, "chat", lambda *a, **k: pytest.fail("must not call the AI"))
    out = service.analyse(COMPLAINT, MvpTask.REDACT_ONLY, VIEWER)
    assert out["status"] == "masked"


def test_bad_ai_format_twice_is_unknown_never_guessed(service: MvpService, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[float] = []

    def bad(*a, **k):  # type: ignore[no-untyped-def]
        calls.append(k.get("temperature", 0.3))
        return "I think it is quite negative!", "ollama test"

    monkeypatch.setattr(svc_mod.llm, "chat", bad)
    out = service.analyse(COMPLAINT, MvpTask.SENTIMENT, VIEWER)
    assert out["result"]["overall"] == "unknown"
    assert _ids(out)["format"] == "fail"
    assert calls == [0.3, 0.0]  # one retry, colder


def test_hallucinated_evidence_is_dropped(service: MvpService, monkeypatch: pytest.MonkeyPatch) -> None:
    reply = (
        '{"overall":"negative","confidence":0.9,"urgency":"high","signals":["refund_request"],'
        '"summary":"[NAME_1] wants a refund.","aspects":['
        '{"aspect":"staff","sentiment":"negative","evidence":"The staff were rude"},'
        '{"aspect":"price","sentiment":"negative","evidence":"prices doubled overnight"}]}'
    )
    monkeypatch.setattr(svc_mod.llm, "chat", lambda *a, **k: (reply, "ollama test"))
    out = service.analyse(COMPLAINT, MvpTask.SENTIMENT, VIEWER)
    assert [a["aspect"] for a in out["result"]["aspects"]] == ["staff"]
    assert out["result"]["dropped"] == 1
    assert out["result"]["needs_review"]
    assert _ids(out)["grounding"] == "warn"
    assert "[NAME_1]" in _flags_invented(out)


def _flags_invented(out: dict) -> list[str]:  # type: ignore[type-arg]
    return out["flags"]["invented"]


def test_made_up_phone_in_answer_is_removed(service: MvpService, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc_mod.llm, "chat", lambda *a, **k: ("Please call 07700 900999 today.", "ollama test"))
    out = service.analyse(COMPLAINT, MvpTask.DRAFT_EMAIL, VIEWER)
    assert "07700 900999" not in out["ai_reply"]
    assert _ids(out)["made_up"] == "warn"


def test_ai_failure_is_reported_not_retried_with_other_text(
    service: MvpService, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*a, **k):  # type: ignore[no-untyped-def]
        raise TimeoutError

    monkeypatch.setattr(svc_mod.llm, "chat", boom)
    out = service.analyse(COMPLAINT, MvpTask.SUMMARISE, VIEWER)
    assert out["status"] == "error"
    assert _ids(out)["ai"] == "fail"


def test_follow_up_keeps_placeholders_and_history(service: MvpService) -> None:
    prompts: list[str] = []
    real_call = service._call

    def spy(task, prompt, masked, provider, temperature=0.3):  # type: ignore[no-untyped-def]
        prompts.append(prompt)
        return real_call(task, prompt, masked, provider, temperature)

    service._call = spy  # type: ignore[method-assign]
    first = service.analyse(COMPLAINT, MvpTask.DRAFT_EMAIL, OFFICER)
    assert first["status"] == "done"
    rid = first["request_id"]
    out = service.follow_up(rid, "Make it shorter, and mention rebecca.stone@example.com again.", OFFICER)
    assert out["status"] == "done" and out["request_id"] == rid
    sent = prompts[-1]
    for s in SECRETS:
        assert s not in sent  # content, history and question: placeholders only
    assert "They asked: Draft a reply to the writer." in sent
    assert "[EMAIL_1]" in out["masked_question"]  # same numbering as the first request
    second = service.follow_up(rid, "And by when?", OFFICER)
    assert second["status"] == "done"
    assert prompts[-1].count("They asked:") == 2


def test_follow_up_unknown_or_unanswered(service: MvpService) -> None:
    with pytest.raises(KeyError):
        service.follow_up("00000000-0000-0000-0000-000000000000", "Hello?", OFFICER)
    masked_only = service.analyse(COMPLAINT, MvpTask.REDACT_ONLY, OFFICER)
    with pytest.raises(KeyError):  # nothing was asked yet, so nothing to follow up
        service.follow_up(masked_only["request_id"], "Hello?", OFFICER)


def test_conversation_keeps_one_numbering(service: MvpService) -> None:
    first = service.analyse(
        "Please write to rebecca.stone@example.com today.", MvpTask.REDACT_ONLY, OFFICER, conversation="new"
    )
    cid = first["request_id"]
    assert "[EMAIL_1]" in first["masked_text"]
    second = service.analyse(
        "Copy tom.reed@example.com and rebecca.stone@example.com as well.",
        MvpTask.REDACT_ONLY,
        OFFICER,
        conversation=cid,
    )
    assert second["request_id"] == cid  # same chat, same vault entry
    assert "[EMAIL_2]" in second["masked_text"] and "[EMAIL_1]" in second["masked_text"]
    assert "tom.reed" not in second["masked_text"] and "rebecca" not in second["masked_text"]
    mapping = service.vault.get(cid)
    assert mapping == {"[EMAIL_1]": "rebecca.stone@example.com", "[EMAIL_2]": "tom.reed@example.com"}


def test_conversation_unknown_or_absent_starts_fresh(service: MvpService) -> None:
    lone = service.analyse("Mail tom.reed@example.com.", MvpTask.REDACT_ONLY, OFFICER)
    again = service.analyse(
        "Mail rebecca.stone@example.com.", MvpTask.REDACT_ONLY, OFFICER, conversation=lone["request_id"]
    )
    assert again["request_id"] != lone["request_id"]  # only chats started as conversations continue
    assert "[EMAIL_1]" in again["masked_text"]
    gone = service.analyse("Mail rebecca.stone@example.com.", MvpTask.REDACT_ONLY, OFFICER, conversation="expired-id")
    assert gone["request_id"] != "expired-id" and "[EMAIL_1]" in gone["masked_text"]
