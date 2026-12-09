"""The component's public surface (privacy_gateway/gateway.py), model packs and the LLM client.

Everything here runs on the rules detector or on fakes, so it needs no model. Every value is made up.
"""

from __future__ import annotations

import json
import tarfile
from pathlib import Path

import httpx
import pytest

import privacy_gateway
from privacy_gateway import (
    EgressBlocked,
    Gateway,
    Held,
    LlmError,
    ModelPackError,
    ModelUnavailable,
    OpenAICompatible,
    UnknownRequest,
    packs,
)
from privacy_gateway.cli import main as cli
from privacy_gateway.engine import model
from privacy_gateway.engine.pack_format import sha256_file

LETTER = "Please update my records. PAN ABCPN1234F, mobile +91 98765 43210, email priya.nair@example.com."


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PRIVACY_GATEWAY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PII_MODEL_PACK", raising=False)
    monkeypatch.setattr(model, "_pack_override", None)
    return tmp_path


def _pack_folder(root: Path, version: str = "1.0.0") -> Path:
    d = root / f"src-{version}"
    d.mkdir()
    (d / "model.onnx").write_bytes(b"weights " + version.encode())
    (d / "tokenizer.json").write_text("{}", encoding="utf-8")
    manifest = {
        "format": "privacy-gateway-model-pack/1",
        "name": "test-model",
        "version": version,
        "precision": "fp16",
        "model": {},
        "files": {
            f: {"sha256": sha256_file(d / f), "bytes": (d / f).stat().st_size} for f in ("model.onnx", "tokenizer.json")
        },
    }
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return d


# ---------------------------------------------------------------- redact / guard / restore
def test_round_trip_on_the_rules_detector() -> None:
    gw = Gateway("rules")
    r = gw.redact(LETTER)
    assert "ABCPN1234F" not in r.text and "98765" not in r.text and "priya.nair" not in r.text
    assert {"[PAN_1]", "[PHONE_1]", "[EMAIL_1]"} <= set(r.placeholders)
    gw.guard(r.text)
    back = gw.restore(r.request_id, "We wrote to [EMAIL_1] about [PAN_1] and [PAN_7].")
    assert back.text == "We wrote to priya.nair@example.com about ABCPN1234F and [PAN_7]."
    assert back.invented == ["[PAN_7]"] and back.unrestored == ["[PHONE_1]"]


def test_guard_blocks_a_visible_id() -> None:
    with pytest.raises(EgressBlocked) as e:
        Gateway("rules").guard("card 4539 1488 0343 6467")
    assert "CARD" in e.value.types


def test_forgotten_and_unknown_requests_cannot_be_restored() -> None:
    gw = Gateway("rules")
    r = gw.redact(LETTER)
    gw.forget(r.request_id)
    with pytest.raises(UnknownRequest):
        gw.restore(r.request_id, "[PAN_1]")
    with pytest.raises(UnknownRequest):
        gw.restore("never-issued", "[PAN_1]")


def test_a_persistent_vault_survives_a_new_gateway(tmp_path: Path) -> None:
    key = "ab" * 32
    r = Gateway("rules", vault_path=tmp_path / "v.db", vault_key=key).redact(LETTER)
    again = Gateway("rules", vault_path=tmp_path / "v.db", vault_key=key)
    assert again.restore(r.request_id, "[PAN_1]").text == "ABCPN1234F"
    assert b"ABCPN1234F" not in (tmp_path / "v.db").read_bytes()
    with pytest.raises(ValueError, match="vault_key"):
        Gateway("rules", vault_path=tmp_path / "w.db")


def test_bad_options_are_refused() -> None:
    with pytest.raises(ValueError):
        Gateway("magic")
    with pytest.raises(ValueError):
        Gateway("rules", checker=True)


def test_hybrid_refuses_to_start_without_a_model(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "BACKEND", "onnx")
    with pytest.raises(ModelUnavailable, match="pack install"):
        Gateway()


# ---------------------------------------------------------------- chat
def test_chat_sends_only_placeholders_and_restores_the_reply() -> None:
    seen: list[list[dict[str, object]]] = []

    def llm(messages: list[dict[str, object]]) -> str:
        seen.append(messages)
        return "Noted. We will write to [EMAIL_1] and call [PHONE_1]."

    messages = [
        {"role": "system", "content": "You answer for the bank."},
        {"role": "user", "content": [{"type": "text", "text": LETTER}]},
        {"role": "user", "content": "Use priya.nair@example.com, not the old address."},
    ]
    reply = Gateway("rules").chat(messages, llm)
    wire = json.dumps(seen[0])
    assert "ABCPN1234F" not in wire and "priya.nair" not in wire and "98765" not in wire
    assert wire.count("[EMAIL_1]") == 2  # one numbering for the whole conversation
    assert reply.text == "Noted. We will write to priya.nair@example.com and call +91 98765 43210."
    assert messages[1]["content"][0]["text"] == LETTER  # type: ignore[index]  # caller's messages untouched
    # Changed on purpose: chat forgets the map once the reply is restored; keep_map=True keeps it.
    gw = Gateway("rules")
    with pytest.raises(UnknownRequest):
        gw.restore(gw.chat(messages, llm).request_id, "[EMAIL_1]")
    kept = gw.chat(messages, llm, keep_map=True)
    assert gw.restore(kept.request_id, "[EMAIL_1]").text == "priya.nair@example.com"


def test_chat_refuses_what_it_cannot_check() -> None:
    gw = Gateway("rules")
    image = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]
    with pytest.raises(TypeError, match="refused"):
        gw.chat([{"role": "user", "content": image}], lambda m: pytest.fail("the LLM was called"))


def test_chat_does_not_send_a_held_text() -> None:
    gw = Gateway("rules")
    risky = [{"role": "user", "content": "Order 12345678 for Mr Whitfield is late."}]
    with pytest.raises(Held) as e:
        gw.chat(risky, lambda m: pytest.fail("the LLM was called"))
    assert "leftover_scan" in e.value.reasons
    assert gw.chat(risky, lambda m: "ok", allow_held=True).text == "ok"
    # Changed on purpose: a held chat no longer leaves its placeholder map behind, and Held carries no id.
    assert e.value.request_id == "" and len(gw.vault) == 0  # type: ignore[arg-type]


# ---------------------------------------------------------------- the LLM client
def _client(handler: object) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def test_openai_compatible_client_posts_chat_completions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert str(request.url) == "https://llm.test/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        assert body["model"] == "m1" and body["temperature"] == 0 and body["stream"] is False
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello [NAME_1]"}}]})

    llm = OpenAICompatible(
        "https://llm.test/v1/", "m1", api_key="test-key", params={"temperature": 0}, client=_client(handler)
    )
    assert llm([{"role": "user", "content": "hi"}]) == "hello [NAME_1]"


def test_openai_compatible_client_errors_carry_no_content() -> None:
    bad_status = OpenAICompatible(
        "https://llm.test/v1", "m", client=_client(lambda r: httpx.Response(500, text="secret echo"))
    )
    with pytest.raises(LlmError, match="HTTP 500") as e:
        bad_status([{"role": "user", "content": "hi"}])
    assert "secret" not in str(e.value)
    bad_shape = OpenAICompatible(
        "https://llm.test/v1", "m", client=_client(lambda r: httpx.Response(200, json={"x": 1}))
    )
    with pytest.raises(LlmError, match="format"):
        bad_shape([{"role": "user", "content": "hi"}])


# ---------------------------------------------------------------- model packs
def test_install_from_a_folder_makes_the_pack_the_one_in_use(home: Path) -> None:
    assert packs.find_pack() is None
    target = packs.install(_pack_folder(home))
    assert target == packs.packs_dir() / "test-model-fp16-1.0.0"
    assert packs.find_pack() == target and packs.active() == target.name
    assert model.resolve_backend() == ("onnx", str(target))


def test_install_from_an_archive_ignores_everything_but_the_pack_files(home: Path) -> None:
    src = _pack_folder(home)
    (src / "evil.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    out = home / "pack.tar.gz"
    with tarfile.open(out, "w:gz") as t:
        for f in src.iterdir():
            t.add(f, arcname=f"anything/{f.name}")
        t.add(src / "evil.sh", arcname="../../escaped.sh")
    target = packs.install(out)
    assert sorted(p.name for p in target.iterdir()) == ["manifest.json", "model.onnx", "tokenizer.json"]
    assert not (home / "escaped.sh").exists()


def test_a_tampered_pack_is_not_installed(home: Path) -> None:
    src = _pack_folder(home)
    # Same length as the original, so the size check passes and the SHA-256 check is what refuses it
    # (the pack reader now also rejects a file of the wrong size, with a different message).
    size = (src / "model.onnx").stat().st_size
    (src / "model.onnx").write_bytes(b"x" * size)
    with pytest.raises(ModelPackError, match="does not match"):
        packs.install(src)
    assert packs.installed() == {}


def test_two_packs_switch_with_use_and_the_environment_wins(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    packs.install(_pack_folder(home, "1.0.0"))
    packs.install(_pack_folder(home, "2.0.0"))
    assert packs.active() == "test-model-fp16-2.0.0"
    packs.activate("test-model-fp16-1.0.0")
    assert packs.find_pack() == packs.packs_dir() / "test-model-fp16-1.0.0"
    with pytest.raises(ModelPackError):
        packs.activate("no-such-pack")
    monkeypatch.setenv("PII_MODEL_PACK", "/somewhere/else")
    assert packs.find_pack() == Path("/somewhere/else")


def test_archive_round_trips(home: Path) -> None:
    out = packs.archive(_pack_folder(home), home / "out.tar.gz")
    assert packs.install(out).name == "test-model-fp16-1.0.0"


# ---------------------------------------------------------------- command line and packaging
def test_cli_pack_install_list_and_redact(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli(["pack", "install", str(_pack_folder(home))]) == 0
    assert cli(["pack", "list"]) == 0
    assert "* test-model-fp16-1.0.0" in capsys.readouterr().out
    assert cli(["pack", "install", str(home / "missing")]) == 2
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("PAN ABCPN1234F"))
    assert cli(["redact", "--rules"]) == 0
    assert capsys.readouterr().out.endswith("PAN [PAN_1]")


def test_importing_the_package_loads_no_model_library() -> None:
    import subprocess
    import sys

    code = "import sys, privacy_gateway; print([m for m in ('torch','gliner','onnxruntime','numpy','transformers') if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr[-500:]
    assert privacy_gateway.__version__ == "0.1.0"


def test_the_public_names_are_exported() -> None:
    for name in ("Event", "Policy", "RestoreIncomplete", "UnsupportedMessage", "VaultStore", "HoldReason"):
        assert name in privacy_gateway.__all__ and hasattr(privacy_gateway, name)
    assert issubclass(privacy_gateway.VaultConfigError, RuntimeError)
    assert isinstance(Gateway("rules").vault, privacy_gateway.VaultStore)


def test_system_prompts_get_the_rules_only_unless_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    from privacy_gateway import gateway as gateway_module

    used: list[tuple[str, str]] = []

    def fake_detect(text: str, system: str, lang: str) -> tuple[list[object], float]:
        used.append((text, system))
        return [], 0.0

    monkeypatch.setattr(gateway_module, "detect", fake_detect)
    gw = Gateway("rules")
    gw.system = "C"  # as the hybrid detector would be, without loading a model
    messages = [{"role": "system", "content": "You answer for the bank."}, {"role": "user", "content": "Hello there."}]
    gw.chat(messages, lambda m: "ok")
    assert used == [("You answer for the bank.", "A"), ("Hello there.", "C")]
    used.clear()
    gw.chat(messages, lambda m: "ok", system_messages="full")
    assert [system for _, system in used] == ["C", "C"]
    with pytest.raises(ValueError):
        gw.chat(messages, lambda m: "ok", system_messages="skip")
