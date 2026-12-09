"""The manual path fails closed, bad input gets a clear error, and no placeholder map is left behind.

Rules detector and fakes only. Every value is made up.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from privacy_gateway import EgressBlocked, Gateway, Held, LlmError, Redacted, UnknownRequest, VaultStore

LETTER = "Please update my records. PAN ABCPN1234F, mobile +91 98765 43210, email priya.nair@example.com."
ORDER = "Order 12345678 is late."  # held for one leftover only: long_digit_run
ORDER_AND_HANDLE = "Order 12345678 is late, ping ops@intranet."  # two leftover kinds


def _size(gw: Gateway) -> int:
    return len(gw.vault)  # type: ignore[arg-type]


def _never(messages: list[dict[str, Any]]) -> str:
    pytest.fail("the LLM was called")


# ---------------------------------------------------------------- redact -> guard, by hand
def test_guard_refuses_a_held_result_unless_told_otherwise() -> None:
    gw = Gateway("rules")
    held = gw.redact(ORDER)
    assert held.held and held.hold_reasons == ["leftover_scan"] and held.leftovers == ["long_digit_run"]
    with pytest.raises(Held) as e:
        gw.guard(held)
    assert e.value.reasons == ["leftover_scan"] and e.value.request_id == held.request_id
    gw.guard(held, allow_held=True)
    gw.guard(held, allow_held={"long_digit_run"})
    with pytest.raises(Held):
        gw.guard(held, allow_held={"uncertain_band"})
    # The map of a held text is kept, so a reviewer can restore it.
    assert _size(gw) == 1


def test_guard_checks_the_text_of_a_result_and_plain_text() -> None:
    gw = Gateway("rules")
    clean = gw.redact(LETTER)
    assert not clean.held
    gw.guard(clean)
    gw.guard(clean.text)
    leaking = Redacted("card 4539 1488 0343 6467", "r1", [], [], False, [], [], "en")
    with pytest.raises(EgressBlocked):
        gw.guard(leaking)
    with pytest.raises(TypeError, match="str or a Redacted"):
        gw.guard(None)  # type: ignore[arg-type]


def test_raise_if_held() -> None:
    gw = Gateway("rules")
    with pytest.raises(Held) as e:
        gw.redact(ORDER).raise_if_held()
    assert "12345678" not in str(e.value)
    clean = gw.redact(LETTER)
    assert clean.raise_if_held() is clean and clean.duration_ms >= 0


# ---------------------------------------------------------------- bad input
def test_text_must_be_a_str() -> None:
    gw = Gateway("rules")
    for bad in (None, b"x", 7, ["x"]):
        with pytest.raises(TypeError, match="text must be a str"):
            gw.redact(bad)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be a str"):
        gw.restore(gw.redact(LETTER).request_id, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be a str"):
        gw.conversation().mask(b"x")  # type: ignore[arg-type]


def test_lang_must_be_a_known_code() -> None:
    gw = Gateway("rules")
    with pytest.raises(ValueError) as e:
        gw.redact("x", lang="it")
    for code in ("en", "hi", "hi-Latn", "de", "fr", "es"):
        assert code in str(e.value)
    with pytest.raises(ValueError, match="lang must be one of"):
        gw.conversation(lang="xx")
    with pytest.raises(ValueError, match="lang must be one of"):
        Gateway("rules", default_lang="it")
    assert gw.redact(LETTER, lang="de").lang == "de"
    assert Gateway("rules", default_lang="fr").redact(LETTER).lang == "fr"


def test_messages_must_be_a_non_empty_list_of_dicts() -> None:
    gw = Gateway("rules")
    with pytest.raises(TypeError, match="list of message dicts"):
        gw.chat("text", _never)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="must not be empty"):
        gw.chat([], _never)
    with pytest.raises(TypeError, match="list of message dicts"):
        gw.chat(["text"], _never)  # type: ignore[list-item]
    with pytest.raises(TypeError, match="llm must be callable"):
        gw.chat([{"role": "user", "content": "hi"}], "not a function")  # type: ignore[arg-type]


def test_constructor_arguments_are_checked(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="vault_key only applies with vault_path"):
        Gateway("rules", vault_key="00" * 32)
    with pytest.raises(ValueError, match="vault_path needs vault_key"):
        Gateway("rules", vault_path=tmp_path / "v.db")
    with pytest.raises(ValueError, match="hold_profile"):
        Gateway("rules", hold_profile="loose")
    with pytest.raises(ValueError, match="vault_ttl"):
        Gateway("rules", vault_ttl=0)
    with pytest.raises(TypeError, match="put, get and delete"):
        Gateway("rules", vault=object())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Policy"):
        Gateway("rules", policy={"allow": []})  # type: ignore[arg-type]
    assert not hasattr(Gateway("rules"), "_lock")


def test_unknown_request_reads_as_a_sentence() -> None:
    message = str(UnknownRequest("x"))
    assert message.startswith("no placeholder map for this request id") and " " in message and "'x'" not in message
    with pytest.raises(KeyError):  # still a KeyError for callers that catch it
        Gateway("rules").restore("never-issued", "[PAN_1]")


# ---------------------------------------------------------------- the vault after chat
def test_an_llm_that_returns_no_text_raises_and_leaves_nothing() -> None:
    gw = Gateway("rules")
    for reply in (None, 42, {"content": "x"}, b"bytes"):
        with pytest.raises(LlmError, match="returned no text"):
            gw.chat([{"role": "user", "content": LETTER}], lambda m, reply=reply: reply)  # type: ignore[misc]
    assert _size(gw) == 0


def test_an_llm_that_raises_leaves_nothing() -> None:
    gw = Gateway("rules")

    def broken(messages: list[dict[str, Any]]) -> str:
        raise ConnectionError("upstream down")

    with pytest.raises(ConnectionError):
        gw.chat([{"role": "user", "content": LETTER}], broken)
    assert _size(gw) == 0


def test_a_held_chat_leaves_nothing() -> None:
    gw = Gateway("rules")
    with pytest.raises(Held) as e:
        gw.chat([{"role": "user", "content": ORDER_AND_HANDLE}], _never)
    assert e.value.request_id == "" and _size(gw) == 0


def test_chat_forgets_the_map_unless_asked_to_keep_it() -> None:
    gw = Gateway("rules")
    messages = [{"role": "user", "content": LETTER}]
    reply = gw.chat(messages, lambda m: "Noted, [PAN_1].")
    assert reply.text == "Noted, ABCPN1234F." and reply.request_id and reply.complete
    assert _size(gw) == 0
    with pytest.raises(UnknownRequest):
        gw.restore(reply.request_id, "[PAN_1]")
    kept = gw.chat(messages, lambda m: "Noted.", keep_map=True)
    assert _size(gw) == 1 and gw.restore(kept.request_id, "[PAN_1]").text == "ABCPN1234F"
    gw.forget(kept.request_id)
    assert _size(gw) == 0
    assert "ABCPN1234F" not in repr(reply) and "ABCPN1234F" not in repr(reply.restored)


def test_allow_held_can_name_the_reasons_it_accepts() -> None:
    gw = Gateway("rules")
    order = [{"role": "user", "content": ORDER}]
    both = [{"role": "user", "content": ORDER_AND_HANDLE}]
    assert gw.chat(order, lambda m: "ok", allow_held={"long_digit_run"}).text == "ok"
    assert gw.chat(order, lambda m: "ok", allow_held=["leftover_scan"]).text == "ok"
    assert gw.chat(order, lambda m: "ok", allow_held="long_digit_run").text == "ok"
    with pytest.raises(Held) as e:  # the email-like leftover is not on the list
        gw.chat(both, _never, allow_held={"long_digit_run"})
    assert e.value.leftovers == ["email_or_upi_like", "long_digit_run"]
    assert gw.chat(both, lambda m: "ok", allow_held={"long_digit_run", "email_or_upi_like"}).text == "ok"
    with pytest.raises(Held):
        gw.chat(order, _never, allow_held={"uncertain_band", "email_or_upi_like"})
    with pytest.raises(Held):
        gw.chat(order, _never, allow_held=set())
    assert _size(gw) == 0


def test_commit_keeps_a_held_map_only_when_asked() -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    conv.mask(ORDER + " PAN ABCPN1234F.")
    with pytest.raises(Held) as e:
        conv.commit()
    assert e.value.request_id == "" and _size(gw) == 0
    with pytest.raises(Held) as e:
        conv.commit(keep_held_map=True)
    assert gw.restore(e.value.request_id, "[PAN_1]").text == "ABCPN1234F"


def test_a_blocked_commit_stores_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    gw = Gateway("rules")
    conv = gw.conversation()
    conv.mask("PAN ABCPN1234F")
    conv._masked.append("card 4539 1488 0343 6467")  # as if a masking step had missed it
    with pytest.raises(EgressBlocked):
        conv.commit()
    assert _size(gw) == 0


# ---------------------------------------------------------------- lifecycle and the vault interface
def test_gateway_is_a_context_manager_and_closes_its_vault(tmp_path: Path) -> None:
    with Gateway("rules", vault_path=tmp_path / "v.db", vault_key="ab" * 32) as gw:
        rid = gw.redact(LETTER).request_id
    with Gateway("rules", vault_path=tmp_path / "v.db", vault_key="ab" * 32) as again:
        assert again.restore(rid, "[PAN_1]").text == "ABCPN1234F"
    with Gateway("rules") as memory:
        assert memory.redact(LETTER).text
    memory.close()  # closing twice, or a vault with nothing to close, is fine


def test_a_vault_of_your_own_only_needs_put_get_delete() -> None:
    class DictVault:
        def __init__(self) -> None:
            self.maps: dict[str, dict[str, str]] = {}
            self.closed = False

        def put(self, mapping: dict[str, str], request_id: str | None = None) -> str:
            request_id = request_id or f"req-{len(self.maps) + 1}"
            self.maps[request_id] = dict(mapping)
            return request_id

        def get(self, request_id: str) -> dict[str, str] | None:
            return self.maps.get(request_id)

        def delete(self, request_id: str) -> None:
            self.maps.pop(request_id, None)

        def close(self) -> None:
            self.closed = True

    store = DictVault()
    assert isinstance(store, VaultStore)
    with Gateway("rules", vault=store) as gw:
        r = gw.redact(LETTER)
        assert r.request_id == "req-1" and gw.restore("req-1", "[PAN_1]").text == "ABCPN1234F"
        gw.forget("req-1")
        assert store.maps == {}
    assert store.closed
    with pytest.raises(ValueError, match="either your own vault"):
        Gateway("rules", vault=store, vault_ttl=60)


def test_vault_ttl_reaches_the_built_in_vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VAULT_PATH", raising=False)
    assert Gateway("rules", vault_ttl=90).vault._ttl == 90  # type: ignore[attr-defined]
    with Gateway("rules", vault_path=tmp_path / "v.db", vault_key="ab" * 32, vault_ttl=45) as gw:
        assert gw.vault._ttl == 45  # type: ignore[attr-defined]


# ---------------------------------------------------------------- the chat hold profile
def test_the_chat_profile_is_passed_to_detect_and_decide_only_when_chosen(monkeypatch: pytest.MonkeyPatch) -> None:
    from privacy_gateway import gateway as gateway_module
    from privacy_gateway.engine.hold import HoldDecision

    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_detect(text: str, system: str, lang: str, **kw: Any) -> tuple[list[Any], float]:
        calls.append(("detect", kw))
        return [], 0.0

    def fake_decide(spans: list[Any], text: str, lang: Any, **kw: Any) -> HoldDecision:
        calls.append(("decide", kw))
        return HoldDecision(False, [], [])

    monkeypatch.setattr(gateway_module, "detect", fake_detect)
    monkeypatch.setattr(gateway_module, "decide", fake_decide)
    # the gateway imports the chat language guess by name, like detect and decide above
    monkeypatch.setattr(gateway_module, "guess_lang_chat", lambda text: "de")

    Gateway("rules").redact("hello")
    assert calls == [("detect", {}), ("decide", {})]  # the default path passes no profile at all
    calls.clear()
    chat = Gateway("rules", hold_profile="chat")
    assert chat.redact("hello").lang == "de"  # the chat language guess
    chat.conversation().mask("hello")
    assert calls == [("detect", {"profile": "chat"}), ("decide", {"profile": "chat"})] * 2
    assert Gateway("rules", hold_profile="chat", default_lang="en").redact("hello").lang == "en"
