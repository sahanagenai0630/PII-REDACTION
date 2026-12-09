"""The native model runtime makes no network connection of its own.

onnxruntime ships with a usage-telemetry client compiled in (its collection endpoint is a string in the
shared library). The component must not send anything anywhere except to the answering LLM the customer
configured, so engine/onnx_ner.py sets ORT_DISABLE_TELEMETRY=1 before onnxruntime is imported.

Two layers:
- always: the variable is set by importing the module, and an operator's own value is left alone;
- opt-in (RUN_EGRESS_TEST=1, needs strace and a model pack): one hybrid redact runs under strace and
  every connect() of the process is inspected. Opt-in because it loads the 600 MB model and because
  strace is not allowed in every CI sandbox. scripts/check_no_egress.sh is the same check as a script.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
SCRIPT = ROOT / "scripts" / "check_no_egress.sh"

_IP_CONNECT = re.compile(r"connect\(.*sa_family=AF_INET6?,")
_ADDRESS = re.compile(r'inet_addr\("([^"]+)"\)|inet_pton\(AF_INET6, "([^"]+)"')


def non_loopback_connects(trace: str) -> list[str]:
    """Addresses of connect() calls in strace output that go to an IP address other than loopback."""
    out: list[str] = []
    for line in trace.splitlines():
        if not _IP_CONNECT.search(line):
            continue  # AF_UNIX and the like: not a network connection
        m = _ADDRESS.search(line)
        address = (m.group(1) or m.group(2)) if m else "unreadable"
        if not (address.startswith("127.") or address == "::1" or address.startswith("::ffff:127.")):
            out.append(address)
    return out


def _env_without(*names: str) -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in names}


def test_importing_the_onnx_module_switches_telemetry_off() -> None:
    code = "import os\nimport privacy_gateway.engine.onnx_ner\nprint(os.environ.get('ORT_DISABLE_TELEMETRY'))\n"
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=_env_without("ORT_DISABLE_TELEMETRY"),
    )
    assert out.returncode == 0, out.stderr[-1500:]
    assert out.stdout.strip() == "1"


def test_telemetry_is_off_in_this_process_too() -> None:
    import privacy_gateway.engine.onnx_ner  # noqa: F401

    assert os.environ.get("ORT_DISABLE_TELEMETRY") is not None


def test_the_variable_is_set_before_onnxruntime_can_be_imported() -> None:
    code = (
        "import sys\n"
        "import privacy_gateway.engine.onnx_ner\n"
        "print('onnxruntime' in sys.modules)\n"  # imported only inside OnnxNer.__init__, after the setting
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-1500:]
    assert out.stdout.strip() == "False"
    source = (ROOT / "privacy_gateway" / "engine" / "onnx_ner.py").read_text(encoding="utf-8")
    assert source.index('os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")') < source.index("import onnxruntime")


def test_an_operators_own_setting_is_kept() -> None:
    code = "import os\nimport privacy_gateway.engine.onnx_ner\nprint(os.environ['ORT_DISABLE_TELEMETRY'])\n"
    env = {**os.environ, "ORT_DISABLE_TELEMETRY": "true"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env=env)
    assert out.returncode == 0, out.stderr[-1500:]
    assert out.stdout.strip() == "true"


def test_the_trace_reader_tells_loopback_from_outside() -> None:
    trace = "\n".join(
        [
            '101 connect(3, {sa_family=AF_UNIX, sun_path="/var/run/nscd/socket"}, 110) = -1 ENOENT',
            '101 connect(4, {sa_family=AF_INET, sin_port=htons(8080), sin_addr=inet_addr("127.0.0.1")}, 16) = 0',
            '102 connect(5, {sa_family=AF_INET6, sin6_port=htons(9), inet_pton(AF_INET6, "::1", &sin6_addr)}, 28) = 0',
            '102 connect(6, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("192.0.2.7")}, 16) = 0',
            '103 connect(7, {sa_family=AF_INET6, sin6_port=htons(443), inet_pton(AF_INET6, "2001:db8::7", &sin6_addr)}, 28) = 0',
        ]
    )
    assert non_loopback_connects(trace) == ["192.0.2.7", "2001:db8::7"]  # documentation addresses, not real hosts
    assert non_loopback_connects("") == []


needs_egress_run = pytest.mark.skipif(
    os.environ.get("RUN_EGRESS_TEST") != "1"
    or shutil.which("strace") is None
    or not (PACK / "manifest.json").is_file(),
    reason="opt-in: set RUN_EGRESS_TEST=1; needs strace and the model pack",
)


@needs_egress_run
def test_one_hybrid_redact_opens_no_connection_outside_this_machine(tmp_path: Path) -> None:
    trace = tmp_path / "trace.txt"
    code = (
        "from privacy_gateway.engine import model\n"
        "from privacy_gateway.engine.detect import detect\n"
        "text = 'Please call Eleanor Whitfield on 98450 12763 about claim CLM-2025-004817.'\n"
        "spans, _ = detect(text, 'C', 'en')\n"
        "assert model.resolve_backend()[0] == 'onnx'\n"
        "assert {s.type.value for s in spans} >= {'NAME', 'PHONE_IN', 'CLAIM_NO'}\n"
    )
    env = {
        **_env_without("PG_MODEL_BACKEND", "PII_MODEL_BACKEND", "ORT_DISABLE_TELEMETRY"),
        "PII_MODEL_PACK": str(PACK),
    }
    env["HF_HUB_OFFLINE"] = "1"
    out = subprocess.run(
        ["strace", "-f", "-qq", "-e", "trace=connect", "-o", str(trace), sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        env=env,
    )
    assert out.returncode == 0, out.stderr[-2000:]
    assert non_loopback_connects(trace.read_text(encoding="utf-8", errors="replace")) == []


@needs_egress_run
def test_the_script_reports_the_same() -> None:
    out = subprocess.run([str(SCRIPT), str(PACK)], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    assert "OK: no connection outside this machine." in out.stdout


def test_the_script_skips_clearly_without_a_pack(tmp_path: Path) -> None:
    if shutil.which("bash") is None:
        pytest.skip("bash is not installed")
    out = subprocess.run([str(SCRIPT), str(tmp_path / "no-pack")], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0
    assert out.stdout.startswith("SKIPPED:")


def test_a_skipped_check_fails_when_it_is_required(tmp_path: Path) -> None:
    """`make check-egress` and a release gate pass --require: a check that watched nothing is not a pass."""
    if shutil.which("bash") is None:
        pytest.skip("bash is not installed")
    out = subprocess.run(
        [str(SCRIPT), "--require", str(tmp_path / "no-pack")], cwd=ROOT, capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 77
    assert out.stdout.startswith("SKIPPED:")
    assert "check_no_egress.sh --require" in (ROOT / "Makefile").read_text(encoding="utf-8")
