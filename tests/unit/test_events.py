"""Events: one per step, to the callback and to the "privacy_gateway" logger, with no text or values.

Rules detector only. Every value is made up.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from privacy_gateway import EgressBlocked, Event, Gateway, Held

LETTER = "Please update my records. PAN ABCPN1234F, mobile +91 98765 43210, email priya.nair@example.com."
HELD = "Order 12345678 is late, says priya.nair@example.com."
SECRETS = ("ABCPN1234F", "98765", "43210", "priya", "nair", "example.com", "12345678", "4539", "6467")


@pytest.fixture
def seen(caplog: pytest.LogCaptureFixture) -> tuple[Gateway, list[Event], pytest.LogCaptureFixture]:
    events: list[Event] = []
    caplog.set_level(logging.INFO, logger="privacy_gateway")
    return Gateway("rules", on_event=events.append), events, caplog


def _records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "privacy_gateway"]


def _assert_no_values(events: list[Event], caplog: pytest.LogCaptureFixture) -> None:
    everything = " ".join(repr(e) for e in events) + " " + " ".join(r.getMessage() for r in _records(caplog))
    everything += " ".join(repr(r.args) for r in _records(caplog))
    for secret in SECRETS:
        assert secret not in everything


def test_redact_emits_one_event_and_one_log_record(seen: Any) -> None:
    gw, events, caplog = seen
    r = gw.redact(LETTER)
    assert len(events) == 1 and len(_records(caplog)) == 1
    event = events[0]
    assert event.kind == "redacted" and event.request_id == r.request_id
    assert event.counts == {"PAN": 1, "PHONE_IN": 1, "EMAIL": 1}
    assert event.hold_reasons == () and event.duration_ms >= 0
    assert _records(caplog)[0].levelno == logging.INFO and "redacted" in _records(caplog)[0].getMessage()
    _assert_no_values(events, caplog)


def test_a_held_chat_emits_one_event_and_one_log_record(seen: Any) -> None:
    gw, events, caplog = seen
    with pytest.raises(Held):
        gw.chat([{"role": "user", "content": HELD}], lambda m: pytest.fail("the LLM was called"))
    assert len(events) == 1 and len(_records(caplog)) == 1
    assert events[0].kind == "held" and events[0].request_id == ""
    assert events[0].hold_reasons == ("leftover_scan",) and events[0].leftovers == ("long_digit_run",)
    assert events[0].counts == {"EMAIL": 1}
    _assert_no_values(events, caplog)


def test_a_blocked_guard_emits_one_event_and_one_log_record(seen: Any) -> None:
    gw, events, caplog = seen
    with pytest.raises(EgressBlocked):
        gw.guard("card 4539 1488 0343 6467 for priya.nair@example.com")
    assert len(events) == 1 and len(_records(caplog)) == 1
    assert events[0].kind == "blocked" and {"CARD", "EMAIL"} <= set(events[0].counts)
    _assert_no_values(events, caplog)
    gw.guard("nothing private here")  # a passing check is not an event
    assert len(events) == 1


def test_restore_and_forget_each_emit_one_event_and_one_log_record(seen: Any) -> None:
    gw, events, caplog = seen
    r = gw.redact(LETTER)
    events.clear()
    caplog.clear()
    gw.restore(r.request_id, "We wrote to [EMAIL_1] about [PAN_1], [PAN_7] and [NAME].")
    assert len(events) == 1 and len(_records(caplog)) == 1
    assert events[0].kind == "restored" and events[0].request_id == r.request_id
    assert events[0].counts == {"restored": 2, "invented": 1, "ambiguous": 1, "leftover": 0}
    gw.restore_json(r.request_id, '{"to": "[EMAIL_1]", "cc": ["[EMAIL_1]", "[PAN_1]"]}')
    assert len(events) == 2 and events[1].counts["restored"] == 2  # one event for the whole JSON text
    gw.forget(r.request_id)
    assert len(events) == 3 and len(_records(caplog)) == 3
    assert events[2] == Event("forgotten", r.request_id)
    _assert_no_values(events, caplog)


def test_a_full_chat_tells_the_whole_story_without_values(seen: Any) -> None:
    gw, events, caplog = seen
    gw.chat([{"role": "user", "content": LETTER}], lambda m: "Noted, [PAN_1].")
    assert [e.kind for e in events] == ["redacted", "restored", "forgotten"]
    assert len({e.request_id for e in events}) == 1
    _assert_no_values(events, caplog)


def test_a_held_redact_is_reported_as_held(seen: Any) -> None:
    gw, events, caplog = seen
    r = gw.redact(HELD)
    assert [e.kind for e in events] == ["held"] and events[0].request_id == r.request_id
    _assert_no_values(events, caplog)


def test_events_are_frozen_and_a_broken_callback_does_not_stop_the_gateway(caplog: pytest.LogCaptureFixture) -> None:
    def broken(event: Event) -> None:
        raise RuntimeError("metrics backend down: priya.nair@example.com")

    caplog.set_level(logging.INFO, logger="privacy_gateway")
    r = Gateway("rules", on_event=broken).redact(LETTER)
    assert r.text.count("[") == 3
    warnings = [x for x in _records(caplog) if x.levelno == logging.WARNING]
    assert len(warnings) == 1 and "RuntimeError" in warnings[0].getMessage()
    assert "priya" not in warnings[0].getMessage()
    with pytest.raises(AttributeError):
        Event("redacted", "r1").kind = "held"  # type: ignore[misc]


def test_a_request_id_that_is_not_a_plain_token_is_not_logged(seen: Any) -> None:
    gw, events, caplog = seen
    gw.redact(LETTER, request_id="case for priya.nair@example.com")
    assert "priya" not in _records(caplog)[0].getMessage()


def test_the_package_logger_has_a_null_handler() -> None:
    handlers = logging.getLogger("privacy_gateway").handlers
    assert any(isinstance(h, logging.NullHandler) for h in handlers)
