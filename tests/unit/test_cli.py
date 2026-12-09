"""The command line: every expected failure is one "error:" line, and nothing private is printed.

Runs on the rules detector and on tiny fake packs in tmp_path; no model is loaded. Every value is
made up.
"""

from __future__ import annotations

import io
import json
import stat
import sys
from pathlib import Path

import pytest

from privacy_gateway import packs
from privacy_gateway.cli import main as cli
from privacy_gateway.engine import model
from privacy_gateway.engine.pack_format import manifest_digest, sha256_file

PAN = "ABCPN1234F"
PACK_ID = "test-model-fp16-1.0.0"
HELD_TEXT = "Order 12345678 is late."  # a long digit run the rules do not mask
needs_server = pytest.mark.skipif(
    not all(__import__("importlib.util").util.find_spec(m) for m in ("fastapi", "uvicorn")),
    reason="the [server] extra is not installed",
)

_SETTINGS = (
    "PRIVACY_GATEWAY_HOME PII_MODEL_PACK PG_MODEL_PACK PG_MODEL_PACK_SHA256 PG_DETECTOR PG_CHECKER "
    "PG_API_KEYS PG_NO_AUTH PG_UPSTREAM_URL PG_UPSTREAM_API_KEY VAULT_PATH VAULT_KEY PG_VAULT_PATH "
    "PG_VAULT_KEY PG_VAULT_KEY_FILE PG_HOLD_PROFILE PG_DEFAULT_LANG PG_ALLOW_VALUES"
).split()


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in _SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PG_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(model, "_pack_override", None, raising=False)
    return tmp_path


def _pack(root: Path, version: str = "1.0.0") -> Path:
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


def _one_error(capsys: pytest.CaptureFixture[str]) -> str:
    """The single "error:" line a failed command printed; fails on a traceback or anything more."""
    captured = capsys.readouterr()
    lines = captured.err.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: "), captured.err
    assert "Traceback" not in captured.err and captured.out == ""
    return lines[0]


def _stdin(monkeypatch: pytest.MonkeyPatch, data: bytes) -> None:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))


# ---------------------------------------------------------------- top level
def test_version_and_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli(["--version"])
    assert e.value.code == 0 and capsys.readouterr().out.startswith("privacy-gateway 0.")
    with pytest.raises(SystemExit):
        cli(["--help"])
    out = capsys.readouterr().out
    for expected in ("exit codes:", "3  held", "4  blocked", "demo", "doctor", "init", "guard", "restore"):
        assert expected in out


def test_usage_mistakes_are_one_line_and_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli([]) == 2
    _one_error(capsys)
    assert cli(["pack"]) == 2
    _one_error(capsys)
    assert cli(["pack", "use"]) == 2
    _one_error(capsys)
    assert cli(["frobnicate"]) == 2
    _one_error(capsys)


# ---------------------------------------------------------------- redact
def test_redact_takes_text_from_an_argument_a_file_or_standard_input(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli(["redact", f"PAN {PAN}", "--rules"]) == 0
    assert capsys.readouterr().out == "PAN [PAN_1]"
    (home / "letter.txt").write_text(f"PAN {PAN} für Jörg\n", encoding="utf-8")
    assert cli(["redact", "--rules", "--file", str(home / "letter.txt")]) == 0
    assert capsys.readouterr().out == "PAN [PAN_1] für Jörg\n"
    _stdin(monkeypatch, f"PAN {PAN} für Jörg".encode())
    assert cli(["redact", "--rules"]) == 0
    assert capsys.readouterr().out == "PAN [PAN_1] für Jörg"
    assert cli(["redact", "--rules", "text", "--file", str(home / "letter.txt")]) == 2
    assert "not both" in _one_error(capsys)
    assert cli(["redact", "--rules", "--file", str(home / "missing.txt")]) == 2
    assert "No such file" in _one_error(capsys)


def test_a_terminal_gets_a_hint_before_the_cli_waits(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr(sys, "stdin", Terminal("hello"))
    assert cli(["redact", "--rules"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "hello" and "reading standard input" in captured.err


def test_redact_refuses_an_unknown_language(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["redact", "--lang", "xx", "hello"]) == 2
    assert "--lang" in _one_error(capsys)


def test_binary_standard_input_is_one_error_line(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _stdin(monkeypatch, b"\xff\xfe\x00PAN")
    assert cli(["redact", "--rules"]) == 2
    assert _one_error(capsys) == "error: the input is not UTF-8 text"


def test_redact_json_carries_positions_and_types_but_no_value(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["redact", f"PAN {PAN}", "--rules", "--json"]) == 0
    captured = capsys.readouterr()
    assert PAN not in captured.out + captured.err
    data = json.loads(captured.out)
    assert data["text"] == "PAN [PAN_1]" and data["held"] is False and data["lang"] == "en"
    assert data["counts"] == {"PAN": 1} and data["request_id"]
    assert data["spans"] == [{"type": "PAN", "placeholder": "[PAN_1]", "start": 4, "end": 14}]
    assert set(data) == {"text", "request_id", "held", "hold_reasons", "leftovers", "lang", "counts", "spans"}


def test_show_spans_lists_types_on_standard_error_only(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["redact", f"PAN {PAN}", "--rules", "--show-spans"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "PAN [PAN_1]" and "[PAN_1]" in captured.err and "4-14" in captured.err
    assert PAN not in captured.err


def test_a_held_text_exits_3_and_explains_why(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["redact", HELD_TEXT, "--rules"]) == 3
    captured = capsys.readouterr()
    assert captured.out == HELD_TEXT
    notice = captured.err.strip().splitlines()
    assert len(notice) == 1 and notice[0].startswith("held for review: leftover_scan")
    assert "docs/component/holds-and-errors.md" in notice[0] and "12345678" not in notice[0]
    assert cli(["redact", HELD_TEXT, "--rules", "--json"]) == 3
    assert json.loads(capsys.readouterr().out)["hold_reasons"] == ["leftover_scan"]


# ---------------------------------------------------------------- vault settings
def test_a_vault_file_without_a_key_is_one_error_line(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VAULT_PATH", str(home / "vault.db"))
    assert cli(["redact", "hello", "--rules"]) == 2
    assert "VAULT_PATH" in _one_error(capsys)
    assert not (home / "vault.db").exists()


def test_a_malformed_vault_key_is_one_error_line(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VAULT_KEY", "zz")
    assert cli(["redact", "hello", "--rules"]) == 2
    assert "VAULT_KEY" in _one_error(capsys)


def test_restore_round_trips_through_a_file_vault(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli(["restore", "--request-id", "abc", "[PAN_1]"]) == 2
    assert "file vault" in _one_error(capsys)
    monkeypatch.setenv("VAULT_PATH", str(home / "vault.db"))
    monkeypatch.setenv("VAULT_KEY", "ab" * 32)
    assert cli(["redact", f"PAN {PAN}", "--rules", "--json"]) == 0
    request_id = json.loads(capsys.readouterr().out)["request_id"]
    assert cli(["restore", "--request-id", request_id, "We hold [PAN_1] and [PAN_9]."]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"We hold {PAN} and [PAN_9]." and "[PAN_9]" in captured.err
    assert cli(["restore", "--request-id", "never-issued", "[PAN_1]"]) == 2
    assert "request id" in _one_error(capsys)


# ---------------------------------------------------------------- guard
def test_guard_exits_4_and_names_the_type_not_the_value(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["guard", f"my PAN is {PAN}"]) == 4
    captured = capsys.readouterr()
    assert captured.err.startswith("blocked:") and "PAN" in captured.err and PAN not in captured.err
    assert cli(["guard", "my PAN is [PAN_1]"]) == 0
    assert capsys.readouterr().out.startswith("ok:")


# ---------------------------------------------------------------- pack
def test_pack_install_prints_the_digest_and_checks_the_expected_one(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = _pack(home)
    assert cli(["pack", "install", str(src), "--sha256", "0" * 64]) == 2
    assert "not the expected model pack" in _one_error(capsys)
    assert cli(["pack", "install", str(src), "--sha256", manifest_digest(src)]) == 0
    out = capsys.readouterr().out
    assert f"installed and in use: {PACK_ID}" in out and f"manifest sha256: {manifest_digest(src)}" in out
    assert cli(["pack", "list", "--json"]) == 0
    (row,) = json.loads(capsys.readouterr().out)
    assert row["name"] == PACK_ID and row["active"] is True and row["manifest_sha256"] == manifest_digest(src)


def test_pack_verify_and_remove(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["pack", "verify"]) == 2
    assert "nothing to verify" in _one_error(capsys)
    cli(["pack", "install", str(_pack(home, "1.0.0"))])
    cli(["pack", "install", str(_pack(home, "2.0.0")), "--no-activate"])
    capsys.readouterr()
    assert cli(["pack", "verify"]) == 0
    assert f"ok: {PACK_ID}" in capsys.readouterr().out
    assert cli(["pack", "verify", "test-model-fp16-2.0.0"]) == 0
    capsys.readouterr()
    assert cli(["pack", "remove", PACK_ID]) == 2
    assert "in use" in _one_error(capsys)
    assert cli(["pack", "remove", "test-model-fp16-2.0.0"]) == 0
    assert capsys.readouterr().out == "removed: test-model-fp16-2.0.0\n"
    assert cli(["pack", "remove", "no-such-pack"]) == 2
    _one_error(capsys)
    (packs.packs_dir() / PACK_ID / "model.onnx").write_bytes(b"WEIGHTS 1.0.0")
    assert cli(["pack", "verify"]) == 2
    assert "does not match its manifest" in _one_error(capsys)
    assert cli(["pack", "remove", PACK_ID, "--force"]) == 0
    assert packs.installed() == {}


def test_an_invalid_manifest_is_one_error_line(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = _pack(home)
    for content in ("{not json", json.dumps({"format": "privacy-gateway-model-pack/1", "files": {}}), "[]"):
        (src / "manifest.json").write_text(content, encoding="utf-8")
        assert cli(["pack", "install", str(src)]) == 2
        _one_error(capsys)


def test_pack_install_help_is_the_install_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli(["pack", "install", "--help"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "usage: privacy-gateway pack install" in out and "--sha256" in out


# ---------------------------------------------------------------- doctor
def test_doctor_json_reports_names_never_values(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets = {
        "PG_API_KEYS": "made-up-caller-key-1",
        "PG_UPSTREAM_API_KEY": "made-up-upstream-key-2",
        "PG_UPSTREAM_URL": "https://llm.invalid/v1",
        "VAULT_KEY": "cd" * 32,
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(model, "BACKEND", "onnx")
    assert cli(["doctor", "--json"]) == 1  # no pack: the hybrid detector is not ready
    out = capsys.readouterr().out
    report = json.loads(out)
    assert all(value not in out for value in secrets.values())
    assert set(secrets) <= set(report["variables_set"]) and "PG_HOME" in report["variables_set"]
    assert report["pack"] is None and report["detectors"] == {
        **report["detectors"],
        "rules": "ready",
        "hybrid": "not ready",
    }
    assert report["vault"] == {"mode": "memory", "key": "set"} and "pack install" in report["next_step"]
    assert report["python"] and report["platform"] and isinstance(report["libraries"]["onnxruntime"], bool)


def test_doctor_shows_the_pack_that_would_load(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _pack(home)
    cli(["pack", "install", str(src)])
    capsys.readouterr()
    cli(["doctor", "--json", "--verify"])
    pack = json.loads(capsys.readouterr().out)["pack"]
    assert pack["id"] == PACK_ID and pack["version"] == "1.0.0" and pack["precision"] == "fp16"
    assert pack["manifest_sha256"] == manifest_digest(src)
    assert pack["structure"] == "ok" and pack["hashes"] == "verified"
    (packs.packs_dir() / PACK_ID / "model.onnx").write_bytes(b"WEIGHTS 1.0.0")
    monkeypatch.setattr(model, "BACKEND", "onnx")
    assert cli(["doctor", "--verify"]) == 1
    out = capsys.readouterr().out
    assert "hybrid detector: NOT ready" in out and "does not match its manifest" in out
    monkeypatch.setenv("VAULT_PATH", str(home / "vault.db"))
    cli(["doctor"])
    assert "PROBLEM: a vault file is set without a vault key" in capsys.readouterr().out


def test_doctor_self_test_masks_a_made_up_sentence(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model, "BACKEND", "onnx")  # no pack: only the rules are tested
    assert cli(["doctor", "--self-test", "--json"]) == 1
    out = capsys.readouterr().out
    assert json.loads(out)["self_test"] == {"rules": "pass", "hybrid": "skipped (not ready)"} and PAN not in out


def test_doctor_reads_the_checker_status_only_when_it_is_on(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from privacy_gateway.engine import escalate

    monkeypatch.setattr(escalate, "checker_status", lambda: "ready", raising=False)
    cli(["doctor", "--json"])
    assert json.loads(capsys.readouterr().out)["checker"]["enabled"] == "no"
    monkeypatch.setenv("PG_CHECKER", "true")
    cli(["doctor", "--json"])
    assert json.loads(capsys.readouterr().out)["checker"] == {"enabled": "yes", "status": "ready"}

    def broken() -> str:
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(escalate, "checker_status", broken, raising=False)
    cli(["doctor", "--json"])
    assert "RuntimeError" in json.loads(capsys.readouterr().out)["checker"]["status"]


# ---------------------------------------------------------------- demo and init
def test_demo_shows_masked_and_restored_text(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["demo", "--rules"]) == 0
    out = capsys.readouterr().out
    for expected in ("--- India", "--- EU", "--- US", "rules only", "made up"):
        assert expected in out
    assert "masked     Please update my KYC. My PAN is [PAN_1]" in out
    assert f"restored   Noted. On file: {PAN}" in out


def test_demo_falls_back_to_the_rules_without_a_pack(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model, "BACKEND", "onnx")
    assert cli(["demo"]) == 0
    assert "rules only (the hybrid detector is not ready" in capsys.readouterr().out


def test_init_writes_a_private_file_once_and_prints_no_key(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = home / "gateway.env"
    assert cli(["init", "--env-file", str(path)]) == 0
    out = capsys.readouterr().out
    values = dict(
        line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line and line[0] != "#"
    )
    # integration: init writes the PG_ name every document and deployment file uses (it wrote VAULT_KEY before)
    assert set(values) == {"PG_API_KEYS", "PG_VAULT_KEY"}
    assert len(values["PG_API_KEYS"]) >= 32 and len(bytes.fromhex(values["PG_VAULT_KEY"])) == 32
    assert all(value not in out for value in values.values())
    assert "PG_API_KEYS" in out and "PG_VAULT_KEY" in out and f"serve --env-file {path} --check" in out
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.read_bytes()
    assert cli(["init", "--env-file", str(path)]) == 2
    assert "already exists" in _one_error(capsys) and path.read_bytes() == before


# ---------------------------------------------------------------- serve
@needs_server
def test_serve_check_accepts_good_settings_from_an_env_file(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = home / "gateway.env"
    env.write_text(
        "# made-up settings\n\nexport PG_API_KEYS='made-up-key-$HOME'\nPG_DETECTOR=hybrid\n", encoding="utf-8"
    )
    monkeypatch.setenv("PG_DETECTOR", "rules")  # a variable that is already set wins over the file
    for name in ("PG_API_KEYS",):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)  # registered with monkeypatch, so the value the CLI sets is removed afterwards
    assert cli(["serve", "--env-file", str(env), "--check"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("ok:") and "detector: rules" in out and "made-up-key" not in out
    assert __import__("os").environ["PG_API_KEYS"] == "made-up-key-$HOME"  # no expansion, quotes removed


@needs_server
def test_serve_check_reports_bad_settings_in_one_line(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PG_DETECTOR", "rules")
    assert cli(["serve", "--check"]) == 2  # no caller keys and PG_NO_AUTH not set
    assert "PG_API_KEYS" in _one_error(capsys)
    # a key from the environment must be at least 16 characters, so the made-up key is a long one
    monkeypatch.setenv("PG_API_KEYS", "made-up-caller-key-7")
    monkeypatch.setenv("PG_DETECTOR", "magic")
    assert cli(["serve", "--check"]) == 2
    assert "made-up-caller-key-7" not in _one_error(capsys)
    monkeypatch.setenv("PG_DETECTOR", "rules")
    monkeypatch.setenv("VAULT_PATH", str(home / "vault.db"))
    assert cli(["serve", "--check"]) == 2
    assert "VAULT" in _one_error(capsys)
    monkeypatch.delenv("VAULT_PATH")
    assert cli(["serve", "--check", "--ssl-certfile", "cert.pem"]) == 2
    assert "go together" in _one_error(capsys)


@needs_server
def test_serve_check_refuses_a_broken_pack(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _pack(home)
    (src / "manifest.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("PG_API_KEYS", "made-up-caller-key-7")
    monkeypatch.setenv("PG_MODEL_PACK", str(src))
    monkeypatch.setenv("PII_MODEL_PACK", str(src))
    monkeypatch.setattr(model, "BACKEND", "onnx")
    assert cli(["serve", "--check"]) == 2
    _one_error(capsys)


@needs_server
def test_a_bad_env_file_is_reported_without_its_content(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("PG_NO_AUTH", "PG_MODEL_BACKEND"):  # registered, so what the CLI sets is removed afterwards
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    env = home / "gateway.env"
    env.write_text("PG_NO_AUTH=true\nmade-up-secret-without-a-name\n", encoding="utf-8")
    assert cli(["serve", "--env-file", str(env), "--check"]) == 2
    error = _one_error(capsys)
    assert "line 2" in error and "made-up-secret" not in error
    assert cli(["serve", "--env-file", str(home / "missing.env"), "--check"]) == 2
    _one_error(capsys)
    env.write_text("PG_NO_AUTH=true\nPG_MODEL_BACKEND=onnx\n", encoding="utf-8")
    assert cli(["serve", "--env-file", str(env), "--check"]) == 2  # read at import: too late in a file
    assert "PG_MODEL_BACKEND cannot be set in an env file" in _one_error(capsys)


@needs_server
def test_serve_passes_tls_arguments_only_when_given(monkeypatch: pytest.MonkeyPatch) -> None:
    from privacy_gateway import server

    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def fake_serve(host: str, port: int, ssl_certfile: str | None = None, ssl_keyfile: str | None = None) -> None:
        calls.append(((host, port), {"ssl_certfile": ssl_certfile, "ssl_keyfile": ssl_keyfile}))

    def plain_serve(host: str, port: int) -> None:
        calls.append(((host, port), {}))

    monkeypatch.setattr(server, "serve", plain_serve)
    assert cli(["serve", "--port", "8211"]) == 0
    assert calls.pop() == (("127.0.0.1", 8211), {})
    assert cli(["serve", "--ssl-certfile", "c.pem", "--ssl-keyfile", "k.pem"]) == 2  # this serve() has no TLS options
    monkeypatch.setattr(server, "serve", fake_serve)
    assert cli(["serve", "--host", "0.0.0.0", "--ssl-certfile", "c.pem", "--ssl-keyfile", "k.pem"]) == 0
    assert calls.pop() == (("0.0.0.0", 8000), {"ssl_certfile": "c.pem", "ssl_keyfile": "k.pem"})


def test_serve_help_lists_the_setting_names(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli(["serve", "--help"])
    out = capsys.readouterr().out
    for expected in (
        "PG_API_KEYS",
        "PG_UPSTREAM_URL",
        "PG_MODEL_PACK_SHA256",
        "--env-file",
        "--check",
        "--ssl-keyfile",
    ):
        assert expected in out


def test_serve_help_names_every_pg_variable_the_package_reads(capsys: pytest.CaptureFixture[str]) -> None:
    """A new PG_ setting must be added to the list in cli.py (_SERVE_VARIABLES), or this fails."""
    import re

    import privacy_gateway

    with pytest.raises(SystemExit):
        cli(["serve", "--help"])
    listed = set(re.findall(r"PG_[A-Z0-9_]+", capsys.readouterr().out))
    read: set[str] = set()
    for source in Path(privacy_gateway.__file__).parent.rglob("*.py"):
        read |= set(re.findall(r"""["'](PG_[A-Z0-9]+(?:_[A-Z0-9]+)*)["']""", source.read_text(encoding="utf-8")))
    assert read - listed == set()
