"""Settings from the environment: a wrong value stops the start and names the variable. Made-up values."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from privacy_gateway import Gateway, config, server
from privacy_gateway.config import ConfigError, GatewayConfig
from privacy_gateway.server import Settings

OURS = ("PG_", "VAULT_", "PII_MODEL_PACK")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test from an environment with none of the gateway's variables, then add keys."""
    import os

    for name in list(os.environ):
        if name.startswith(OURS):
            monkeypatch.delenv(name)
    monkeypatch.setenv("PG_API_KEYS", "made-up-caller-key")  # 16 characters or more, as the service requires
    monkeypatch.setenv("PG_DETECTOR", "rules")


def test_the_server_and_the_config_module_share_one_error_class() -> None:
    assert server.ConfigError is config.ConfigError and issubclass(ConfigError, RuntimeError)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PG_DETECTOR", "banana"),
        ("PG_UPSTREAM_TIMEOUT", "abc"),
        ("PG_UPSTREAM_TIMEOUT", "0"),
        ("PG_UPSTREAM_TIMEOUT", "-5"),
        ("PG_UPSTREAM_TIMEOUT", "nan"),
        ("PG_UPSTREAM_URL", "notaurl"),
        ("PG_UPSTREAM_URL", "ftp://llm.example/v1"),
        ("PG_UPSTREAM_URL", "https://"),
        ("PG_NO_AUTH", "treu"),
        ("PG_CHECKER", "on"),
        ("PG_KEEP_MAPS", "maybe"),
        ("PG_SYSTEM_MESSAGES", "all"),
        ("PG_HOLD_PROFILE", "relaxed"),
        ("PG_DEFAULT_LANG", "english"),
        ("PG_ALLOW_HELD", "Leftover Scan!"),
        ("PG_MAX_BODY_BYTES", "big"),
        ("PG_MAX_TEXT_CHARS", "0"),
        ("PG_MAX_CONCURRENCY", "1.5"),
        ("PG_FORWARD_FIELDS", "messages"),
        ("PG_FORWARD_FIELDS", "Bad Name"),
        ("PG_API_KEYS_FILE", "/nonexistent/keys.txt"),
        ("PG_UPSTREAM_API_KEY_FILE", "/nonexistent/key.txt"),
    ],
)
def test_a_wrong_value_raises_and_names_the_variable(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=name):
        Settings.from_env()


def test_the_error_does_not_repeat_the_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_UPSTREAM_URL", "notaurl-with-a-pasted-secret")
    with pytest.raises(ConfigError) as e:
        Settings.from_env()
    assert "pasted-secret" not in str(e.value)


def test_defaults() -> None:
    cfg = Settings.from_env()
    assert cfg.api_keys == ("made-up-caller-key",) and cfg.detector == "rules" and cfg.no_auth is False
    assert cfg.upstream_url is None and cfg.upstream_timeout == 120.0 and cfg.system_messages == "rules"
    assert cfg.allow_held is False and cfg.keep_maps is False and cfg.forward_fields == ()
    assert (cfg.max_body_bytes, cfg.max_text_chars, cfg.max_concurrency) == (2_000_000, 50_000, 4)
    assert cfg.hold_profile is None and cfg.default_lang is None and cfg.allow_values == ()


def test_every_setting_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    values = {
        "PG_UPSTREAM_URL": "https://llm.example/v1/",
        "PG_UPSTREAM_API_KEY": "upstream-key",
        "PG_UPSTREAM_MODEL": "house-model",
        "PG_UPSTREAM_TIMEOUT": "30.5",
        "PG_API_KEYS": "made-up-key-number-one, made-up-key-number-two",
        "PG_NO_AUTH": "no",
        "PG_SYSTEM_MESSAGES": "full",
        "PG_HOLD_PROFILE": "chat",
        "PG_DEFAULT_LANG": "hi-Latn",
        "PG_ALLOW_HELD": "long_digit_run, uncertain_band",
        "PG_ALLOW_VALUES": "support@bank.example, Northwind Bank",
        "PG_FORWARD_FIELDS": "service_tier,user",
        "PG_KEEP_MAPS": "YES",
        "PG_MAX_BODY_BYTES": "1000",
        "PG_MAX_TEXT_CHARS": "200",
        "PG_MAX_CONCURRENCY": "2",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    cfg = Settings.from_env()
    assert cfg.upstream_url == "https://llm.example/v1" and cfg.upstream_api_key == "upstream-key"
    assert cfg.upstream_model == "house-model" and cfg.upstream_timeout == 30.5
    assert (
        cfg.api_keys == ("made-up-key-number-one", "made-up-key-number-two")
        and cfg.no_auth is False
        and cfg.system_messages == "full"
    )
    assert cfg.hold_profile == "chat" and cfg.default_lang == "hi-Latn"
    assert cfg.allow_held == ("long_digit_run", "uncertain_band")
    assert cfg.allow_values == ("support@bank.example", "Northwind Bank")
    assert cfg.forward_fields == ("service_tier", "user") and cfg.keep_maps is True
    assert (cfg.max_body_bytes, cfg.max_text_chars, cfg.max_concurrency) == (1000, 200, 2)
    assert "upstream-key" not in repr(cfg) and "number-one" not in repr(cfg)  # keys stay out of logs and tracebacks


@pytest.mark.parametrize(("raw", "expected"), [("true", True), ("1", True), ("false", False), ("No", False)])
def test_allow_held_as_a_switch(monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool) -> None:
    monkeypatch.setenv("PG_ALLOW_HELD", raw)
    assert Settings.from_env().allow_held is expected


def test_keys_can_come_from_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    keys = tmp_path / "keys.txt"
    keys.write_text(
        "# callers\nmade-up-file-key-one\n\nmade-up-file-key-two, made-up-file-key-three\nmade-up-caller-key\n"
    )
    upstream = tmp_path / "upstream.txt"
    upstream.write_text("upstream-from-file\n")
    monkeypatch.setenv("PG_API_KEYS_FILE", str(keys))
    monkeypatch.setenv("PG_UPSTREAM_API_KEY_FILE", str(upstream))
    cfg = Settings.from_env()
    assert cfg.api_keys == (
        "made-up-caller-key",
        "made-up-file-key-one",
        "made-up-file-key-two",
        "made-up-file-key-three",
    )
    assert cfg.upstream_api_key == "upstream-from-file"

    monkeypatch.delenv("PG_API_KEYS")
    assert Settings.from_env().api_keys == (
        "made-up-file-key-one",
        "made-up-file-key-two",
        "made-up-file-key-three",
        "made-up-caller-key",
    )

    monkeypatch.setenv("PG_UPSTREAM_API_KEY", "also-set")
    with pytest.raises(ConfigError, match="PG_UPSTREAM_API_KEY_FILE"):
        Settings.from_env()


def test_no_keys_is_refused_unless_no_auth_is_set_on_purpose(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PG_API_KEYS")
    with pytest.raises(ConfigError, match="PG_API_KEYS"):
        Settings.from_env()
    monkeypatch.setenv("PG_NO_AUTH", "true")
    assert Settings.from_env().no_auth is True


# ---------------------------------------------------------------- GatewayConfig
def test_gateway_config_from_env_creates_a_rules_gateway() -> None:
    cfg = GatewayConfig.from_env()
    assert cfg == GatewayConfig(detector="rules")
    gw = cfg.create()
    assert isinstance(gw, Gateway) and gw.detector == "rules"
    assert gw.redact("PAN ABCPN1234F").text == "PAN [PAN_1]"


def test_gateway_config_is_frozen_and_checked() -> None:
    cfg = GatewayConfig(detector="rules")
    with pytest.raises(AttributeError):
        cfg.detector = "hybrid"  # type: ignore[misc]
    with pytest.raises(ConfigError, match="PG_DETECTOR"):
        GatewayConfig(detector="banana")
    with pytest.raises(ConfigError, match="PG_CHECKER"):
        GatewayConfig(detector="rules", checker=True)


def test_only_settings_that_were_given_reach_the_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, dict[str, Any]]] = []

    class Recorder:
        def __init__(self, detector: str, **kwargs: Any) -> None:
            seen.append((detector, kwargs))

    monkeypatch.setattr("privacy_gateway.gateway.Gateway", Recorder)
    GatewayConfig(detector="rules").create()
    GatewayConfig(detector="rules", hold_profile="chat", default_lang="de", vault_ttl=600).create(preload=True)
    assert seen[0] == ("rules", {})
    assert seen[1] == ("rules", {"hold_profile": "chat", "default_lang": "de", "vault_ttl": 600, "preload": True})


def test_allow_values_become_a_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_ALLOW_VALUES", "support@bank.example")
    cfg = GatewayConfig.from_env()
    assert cfg.allow_values == ("support@bank.example",)
    gw = cfg.create()
    text = gw.redact("Write to support@bank.example or to meera.iyer@example.com.").text
    assert "support@bank.example" in text and "meera.iyer@example.com" not in text


def test_the_vault_reads_its_own_variables_and_a_wrong_one_is_a_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VAULT_PATH", str(tmp_path / "maps.db"))
    cfg = GatewayConfig.from_env()
    assert cfg.vault_path is None  # left to the vault, which knows every name it accepts
    with pytest.raises(ConfigError, match="VAULT_PATH"):
        cfg.create()
    monkeypatch.setenv("VAULT_KEY", "abc123")
    with pytest.raises(ConfigError) as e:
        cfg.create()
    assert "abc123" not in str(e.value)
    monkeypatch.setenv("VAULT_KEY", "0f" * 32)
    gw = cfg.create()
    try:
        assert getattr(gw.vault, "persistent", False) is True
    finally:
        gw.vault.close()  # type: ignore[attr-defined]
    monkeypatch.setenv("VAULT_TTL_SECONDS", "soon")
    with pytest.raises(ConfigError, match="VAULT_TTL_SECONDS"):
        cfg.create()


def test_a_vault_given_in_code_is_checked_and_its_key_is_not_printed(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="vault_key"):
        GatewayConfig(detector="rules", vault_path=str(tmp_path / "maps.db"))
    with pytest.raises(ConfigError, match="vault_key") as e:
        GatewayConfig(detector="rules", vault_path=str(tmp_path / "maps.db"), vault_key="abc123")
    assert "abc123" not in str(e.value)
    cfg = GatewayConfig(detector="rules", vault_path=str(tmp_path / "maps.db"), vault_key="0f" * 32, vault_ttl=600)
    assert "0f0f" not in repr(cfg)
    gw = cfg.create()
    try:
        assert getattr(gw.vault, "persistent", False) is True
    finally:
        gw.vault.close()  # type: ignore[attr-defined]


def test_a_gateway_that_cannot_start_is_a_config_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    monkeypatch.setenv("VAULT_PATH", str(blocker / "maps.db"))  # its parent is a file
    monkeypatch.setenv("VAULT_KEY", "0f" * 32)
    with pytest.raises(ConfigError):
        GatewayConfig.from_env().create()


# ---------------------------------------------------------------- serve()
def test_serve_passes_tls_and_connection_limits_to_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: calls.append(kwargs))
    server.serve("127.0.0.1", 8229, ssl_certfile="cert.pem", ssl_keyfile="key.pem")
    assert calls[0]["ssl_certfile"] == "cert.pem" and calls[0]["ssl_keyfile"] == "key.pem"
    assert calls[0]["limit_concurrency"] >= 4 and calls[0]["timeout_keep_alive"] > 0
    assert calls[0]["host"] == "127.0.0.1" and calls[0]["port"] == 8229 and calls[0]["server_header"] is False
    with pytest.raises(ConfigError, match="certificate"):
        server.serve(ssl_certfile="cert.pem")


def test_serve_turns_a_gateway_that_cannot_start_into_a_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: pytest.fail("the service must not start"))
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    monkeypatch.setenv("VAULT_PATH", str(blocker / "maps.db"))
    monkeypatch.setenv("VAULT_KEY", "0f" * 32)
    with pytest.raises(ConfigError):
        server.serve()


def test_plaintext_public_host() -> None:
    f = config.plaintext_public_host
    assert f("http://llm.example.com/v1") == "llm.example.com" and f("http://203.0.113.9:8000/v1") == "203.0.113.9"
    for private in (
        None,
        "https://llm.example.com/v1",
        "http://localhost:11434/v1",
        "http://127.0.0.1/v1",
        "http://[::1]:8000/v1",
        "http://10.1.2.3/v1",
        "http://192.168.1.20:8000/v1",
        "http://ollama:11434/v1",
        "http://llm.svc.cluster.local/v1",
    ):
        assert f(private) is None
