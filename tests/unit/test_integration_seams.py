"""The parts of the package work together with the real code in place: no fakes at the seams.

Rules detector, made-up values only. The upstream LLM is an httpx mock that records what it is sent.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from privacy_gateway import Gateway, GatewayConfig, Held, StreamRestorer
from privacy_gateway.engine import escalate
from privacy_gateway.server import Settings, create_app

KEY = {"Authorization": "Bearer made-up-caller-key"}  # 16 characters or more, as the service requires
DATED = "Today is 2026-12-07."  # held under the letters profile (a long run of digits), not under chat
SUPPORT = "support@acme-insurance.example"
PG_VARIABLES = (
    "PG_DETECTOR PG_CHECKER PG_HOLD_PROFILE PG_DEFAULT_LANG PG_ALLOW_VALUES PG_ALLOW_HELD PG_API_KEYS "
    "PG_API_KEYS_FILE PG_NO_AUTH PG_UPSTREAM_URL PG_UPSTREAM_API_KEY PG_UPSTREAM_API_KEY_FILE PG_UPSTREAM_MODEL "
    "PG_KEEP_MAPS PG_FORWARD_FIELDS PG_VAULT_PATH PG_VAULT_KEY PG_VAULT_KEY_FILE PG_VAULT_TTL_SECONDS "
    "PG_VAULT_MAX_ENTRIES VAULT_PATH VAULT_KEY VAULT_TTL_SECONDS PG_CHECKER_URL PG_CHECKER_MODEL "
    "PG_CHECKER_ALLOW_REMOTE OLLAMA_URL OLLAMA_MODEL"
).split()


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in PG_VARIABLES:
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------- library: hold profile and vault
def test_the_chat_profile_reaches_the_real_detector_and_hold_logic() -> None:
    assert Gateway("rules").redact(DATED).held
    chat = Gateway("rules", hold_profile="chat")
    assert not chat.redact(DATED).held
    assert chat.redact("Reference 12345678 please.").held  # a bare 8-digit number is held under both
    with pytest.raises(Held):
        chat.chat([{"role": "user", "content": "Reference 12345678 please."}], lambda messages: "ok")


def test_vault_ttl_does_not_bypass_the_pg_vault_variables(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Gateway(vault_ttl=...) used to read only the older VAULT_ names and fell back to memory."""
    key_file = tmp_path / "vault.key"
    key_file.write_text("ab" * 32 + "\n", encoding="utf-8")
    monkeypatch.setenv("PG_VAULT_PATH", str(tmp_path / "vault.db"))
    monkeypatch.setenv("PG_VAULT_KEY_FILE", str(key_file))
    with Gateway("rules", vault_ttl=60) as gw:
        assert getattr(gw.vault, "persistent", False) is True
        masked = gw.redact("PAN ABCPN1234F")
    with Gateway("rules") as again:  # the map survived in the file
        assert again.restore(masked.request_id, masked.text).text == "PAN ABCPN1234F"


def test_gateway_config_builds_the_gateway_the_environment_describes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_DETECTOR", "rules")
    monkeypatch.setenv("PG_HOLD_PROFILE", "chat")
    monkeypatch.setenv("PG_DEFAULT_LANG", "de")
    monkeypatch.setenv("PG_ALLOW_VALUES", SUPPORT)
    gw = GatewayConfig.from_env().create()
    r = gw.redact(f"{DATED} Write to {SUPPORT} or to meera.iyer@example.com.")
    assert (r.lang, r.held) == ("de", False)
    assert SUPPORT in r.text and "meera.iyer@example.com" not in r.text


def test_a_stream_is_restored_through_the_public_names() -> None:
    gw = Gateway("rules")
    masked = gw.redact("Write to meera.iyer@example.com.")
    restorer = StreamRestorer(gw, masked.request_id)
    out = "".join(restorer.feed(piece) for piece in ("We wrote to [EM", "AIL_1] today.")) + restorer.flush()
    assert out == "We wrote to meera.iyer@example.com today."


# ---------------------------------------------------------------- service: settings from the environment
class Upstream:
    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.client = httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        message = {"role": "assistant", "content": "Noted."}
        return httpx.Response(200, json={"id": "c1", "choices": [{"index": 0, "message": message}]})


def service(monkeypatch: pytest.MonkeyPatch, **env: str) -> tuple[TestClient, Upstream]:
    values = {
        "PG_DETECTOR": "rules",
        "PG_API_KEYS": "made-up-caller-key",
        "PG_UPSTREAM_URL": "https://llm.test/v1",
        **env,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    up = Upstream()
    return TestClient(create_app(Settings.from_env(), upstream=up.client), raise_server_exceptions=False), up


def ask(client: TestClient, text: str) -> httpx.Response:
    body = {"model": "m1", "messages": [{"role": "user", "content": text}]}
    return client.post("/v1/chat/completions", headers=KEY, json=body)


def test_the_service_holds_a_dated_prompt_by_default_and_not_with_the_chat_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, up = service(monkeypatch)
    r = ask(client, DATED)
    assert r.status_code == 422 and r.json()["error"]["code"] == "held"
    assert up.bodies == []

    client, up = service(monkeypatch, PG_HOLD_PROFILE="chat")
    assert ask(client, DATED).status_code == 200
    assert up.bodies[0]["messages"][0]["content"] == DATED


def test_the_service_passes_allow_held_reasons_through(monkeypatch: pytest.MonkeyPatch) -> None:
    client, up = service(monkeypatch, PG_ALLOW_HELD="long_digit_run")
    assert ask(client, DATED).status_code == 200  # held only for that leftover: allowed through
    assert len(up.bodies) == 1


def test_the_service_passes_default_lang_and_allow_values_through(monkeypatch: pytest.MonkeyPatch) -> None:
    client, up = service(monkeypatch, PG_DEFAULT_LANG="de", PG_ALLOW_VALUES=SUPPORT)
    r = client.post("/v1/redact", headers=KEY, json={"text": f"Write to {SUPPORT} or to meera.iyer@example.com."})
    assert r.status_code == 200
    body = r.json()
    assert body["lang"] == "de"
    assert SUPPORT in body["text"] and "meera.iyer@example.com" not in body["text"]


def test_health_shows_details_only_with_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = service(monkeypatch, PG_HOLD_PROFILE="chat")
    assert client.get("/health").json() == {"status": "ok"}
    detail = client.get("/health", headers=KEY).json()
    assert detail["detector"] == "rules" and detail["hold_profile"] == "chat" and detail["checker"] == "off"
    assert detail["upstream_configured"] is True


def test_a_remote_checker_endpoint_is_reported_as_refused_without_a_request(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_call(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the checker endpoint must not be contacted")

    monkeypatch.setattr(escalate.httpx, "get", no_call)
    monkeypatch.setattr(escalate.httpx, "post", no_call)
    monkeypatch.setattr(escalate, "OLLAMA_URL", "https://llm.example.com")
    monkeypatch.setattr(escalate, "_warned_remote", False)  # the warning is given once per process
    with pytest.warns(RuntimeWarning, match="does not point at a local host"):  # said once, without the URL
        assert escalate.checker_status() == "refused_remote"
