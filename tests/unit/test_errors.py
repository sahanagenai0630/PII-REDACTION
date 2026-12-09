"""Every error the package raises on purpose shares one base, and keeps the built-in base it had."""

from __future__ import annotations

import subprocess
import sys

import pytest

import privacy_gateway as pg
from privacy_gateway.engine import guard, llm

# error class -> the base it had before PrivacyGatewayError existed
OLD_BASES: list[tuple[type[BaseException], type[BaseException]]] = [
    (pg.Held, RuntimeError),
    (pg.UnknownRequest, KeyError),
    (pg.RestoreIncomplete, RuntimeError),
    (pg.UnsupportedMessage, TypeError),
    (pg.EgressBlocked, Exception),
    (pg.LlmError, RuntimeError),
    (pg.ModelUnavailable, RuntimeError),
    (pg.ModelPackConflict, pg.ModelUnavailable),
    (pg.ModelPackError, RuntimeError),
    (pg.VaultConfigError, RuntimeError),
    (pg.VaultFull, RuntimeError),
    (pg.ConfigError, RuntimeError),
]


@pytest.mark.parametrize(("error", "old_base"), OLD_BASES, ids=lambda v: v.__name__)
def test_each_error_has_the_common_base_and_its_old_one(error: type[BaseException], old_base: type[BaseException]):
    assert issubclass(error, pg.PrivacyGatewayError)
    assert issubclass(error, old_base)


def test_one_except_clause_catches_a_held_and_a_blocked_text():
    gw = pg.Gateway("rules")
    with pytest.raises(pg.PrivacyGatewayError):
        gw.guard("PAN ABCPN1234F")  # a synthetic PAN left visible
    with pytest.raises(pg.PrivacyGatewayError):
        gw.restore("no-such-request", "[NAME_1]")


def test_the_guard_error_is_one_class_under_every_import_path():
    assert pg.EgressBlocked is guard.EgressBlocked is llm.EgressBlocked


def test_the_new_names_are_exported():
    for name in (
        "AsyncGateway",
        "AsyncOpenAICompatible",
        "ConfigError",
        "GatewayConfig",
        "ModelPackConflict",
        "PrivacyGatewayError",
        "StreamRestorer",
        "VaultFull",
    ):
        assert name in pg.__all__ and hasattr(pg, name)


def test_importing_the_package_loads_no_web_framework_or_integration():
    code = (
        "import sys, privacy_gateway\n"
        "heavy = {'torch', 'gliner', 'onnxruntime', 'numpy', 'transformers', 'tokenizers',\n"
        "         'fastapi', 'starlette', 'uvicorn', 'langchain', 'langchain_core'}\n"
        "print(sorted(heavy & {m.split('.')[0] for m in sys.modules}))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
