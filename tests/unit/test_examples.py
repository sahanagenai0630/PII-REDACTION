"""The scripts in examples/ are part of the product: each one must run as written.

Every example that needs no model, no network and no extra package is run here as its own process,
the way a reader would run it. Two things are checked: it exits with code 0, and none of the
made-up private values of that example appears in a line it prints as "sent to the LLM".
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
SENT = "sent to the LLM:"

IBAN = "DE89 3704 0044 0532 0130 00"
EMAIL = "mira.falk@example.com"
CARD = "4111 1111 1111 1111"
PAN = "ABCPE1234F"
PHONE = "98765 43210"

# script -> the private values it feeds in. Each must be masked before the "sent to the LLM" lines.
RUNNABLE = {
    "01_rules_quickstart.py": (IBAN, PAN, EMAIL, PHONE),
    "03_chat_with_callable.py": (CARD, EMAIL),
    "04_conversation_rag.py": (IBAN, EMAIL),
    "05_handle_held.py": (CARD, EMAIL),
    "06_persistent_vault.py": (IBAN, EMAIL),
    "07_policy_allow_list.py": (EMAIL,),
    "08_streaming_restore.py": (IBAN, EMAIL),
    "09_async.py": (IBAN, EMAIL, CARD),
}
# Need a running service, an LLM endpoint or an SDK that is not a dependency: documented as not run.
NOT_RUN = {"10_service_curl.sh", "11_openai_sdk_via_service.py", "12_langchain_via_service.py", "client.ts"}


def _run(script: str, **extra_env: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        # the working tree's package, also when the test runner was not started from the repository root
        "PYTHONPATH": os.pathsep.join(p for p in (str(ROOT), os.environ.get("PYTHONPATH", "")) if p),
        "PYTHONIOENCODING": "utf-8",
        "HF_HUB_OFFLINE": "1",
        **extra_env,
    }
    # The examples must behave the same whatever vault the developer's shell points at.
    for name in ("VAULT_PATH", "VAULT_KEY", "PG_VAULT_PATH", "PG_VAULT_KEY", "PG_VAULT_KEY_FILE"):
        env.pop(name, None)
    return subprocess.run(
        [sys.executable, str(EXAMPLES / script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        cwd=ROOT,
        env=env,
    )


def _compact(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("script", sorted(RUNNABLE))
def test_example_runs_and_sends_no_private_value(script: str) -> None:
    done = _run(script)
    assert done.returncode == 0, f"{script} failed:\n{done.stderr[-2000:]}"

    sent = [line for line in done.stdout.splitlines() if SENT in line]
    assert sent, f"{script} printed no '{SENT}' line"
    for line in sent:
        outgoing = line.split(SENT, 1)[1]
        for value in RUNNABLE[script]:
            assert value not in outgoing, f"{script}: a private value is in a '{SENT}' line"
            assert _compact(value) not in _compact(outgoing), f"{script}: a private value is in a '{SENT}' line"
    assert any("[" in line and "_1]" in line for line in sent), f"{script}: no placeholder was sent"


@pytest.mark.parametrize("script", sorted(RUNNABLE))
def test_example_really_feeds_the_values_it_is_checked_for(script: str) -> None:
    """Guards the check above: a value that is not in the script would pass it for the wrong reason."""
    source = (EXAMPLES / script).read_text(encoding="utf-8")
    for value in RUNNABLE[script]:
        assert value in source, f"{script} no longer contains {value!r}; update RUNNABLE"


def test_hybrid_example_exits_cleanly_without_a_model_pack(tmp_path: Path) -> None:
    """02 needs a model pack. Without one it must say so and exit 0, not crash and not fall back."""
    empty = str(tmp_path / "no-packs-here")
    done = _run(
        "02_hybrid_with_pack.py",
        PG_HOME=empty,
        PRIVACY_GATEWAY_HOME=empty,
        PG_MODEL_PACK="",
        PII_MODEL_PACK="",
        PII_MODEL_BACKEND="onnx",
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert "did not run" in done.stdout
    assert SENT not in done.stdout


def test_every_example_is_either_run_or_listed_as_not_run() -> None:
    files = {p.name for p in EXAMPLES.iterdir() if p.is_file() and p.name != "README.md"}
    assert files == set(RUNNABLE) | NOT_RUN | {"02_hybrid_with_pack.py"}


def test_examples_not_run_say_so() -> None:
    for name in sorted(NOT_RUN - {"10_service_curl.sh"}):
        head = (EXAMPLES / name).read_text(encoding="utf-8")[:1200].upper()
        assert "NOT RUN" in head or "UNTESTED" in head, f"{name} must say that it is not tested"
    readme = (EXAMPLES / "README.md").read_text(encoding="utf-8")
    for name in sorted(NOT_RUN | set(RUNNABLE)):
        assert name in readme, f"examples/README.md does not list {name}"
