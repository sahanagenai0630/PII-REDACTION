"""Choosing the model at start-up: a wrong pack fails at once, and one pack serves the whole process.

No model is loaded here: the checks run on made-up pack folders and a stand-in model object.
"""

from __future__ import annotations

import json
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from privacy_gateway.engine import model
from privacy_gateway.engine.model import ModelPackConflict, ModelUnavailable
from privacy_gateway.engine.pack_format import ModelPackError, sha256_file

ROOT = Path(__file__).resolve().parents[2]


def _pack(folder: Path, model_settings: dict[str, object] | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "model.onnx").write_bytes(b"not a real model")
    (folder / "tokenizer.json").write_text("{}", encoding="utf-8")
    manifest = {
        "format": "privacy-gateway-model-pack/1",
        "name": "made-up",
        "version": "1.0.0",
        "model": model_settings if model_settings is not None else {},
        "files": {f: {"sha256": sha256_file(folder / f)} for f in ("model.onnx", "tokenizer.json")},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


@pytest.fixture(autouse=True)
def clean_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No pack from the environment or the user's home, nothing loaded, backend "auto"."""
    monkeypatch.setenv("PRIVACY_GATEWAY_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PII_MODEL_PACK", raising=False)
    monkeypatch.setattr(model, "_pack_override", None)
    monkeypatch.setattr(model, "_model", None)
    monkeypatch.setattr(model, "_loaded_pack", None)
    monkeypatch.setattr(model, "BACKEND", "auto")


# ---------------------------------------------------------------- a wrong pack fails at start
def test_a_pack_path_from_the_environment_that_does_not_exist_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PII_MODEL_PACK", "/nonexistent")
    with pytest.raises(ModelUnavailable, match="/nonexistent"):
        model.resolve_backend()


def test_a_pack_path_given_in_code_that_does_not_exist_is_refused() -> None:
    model.use_pack("/nonexistent")
    with pytest.raises(ModelUnavailable, match="/nonexistent"):
        model.resolve_backend()


def test_a_bad_pack_is_not_quietly_replaced_by_another_model(monkeypatch: pytest.MonkeyPatch) -> None:
    # under "auto" the PyTorch model may be installed; a configured pack that is broken must still stop
    monkeypatch.setenv("PII_MODEL_PACK", "/nonexistent")
    for backend in ("auto", "onnx"):
        monkeypatch.setattr(model, "BACKEND", backend)
        with pytest.raises(ModelUnavailable, match="/nonexistent"):
            model.resolve_backend()


@pytest.mark.parametrize("missing", ["manifest.json", "model.onnx", "tokenizer.json"])
def test_a_pack_folder_without_one_of_its_files_is_refused(tmp_path: Path, missing: str) -> None:
    pack = _pack(tmp_path / "pack")
    (pack / missing).unlink()
    model.use_pack(pack)
    with pytest.raises(ModelUnavailable) as e:
        model.resolve_backend()
    assert str(pack) in str(e.value)


def test_a_manifest_that_is_not_a_pack_manifest_is_refused(tmp_path: Path) -> None:
    pack = _pack(tmp_path / "pack")
    for content in ("not json", "[]", '{"format": "something-else/9", "files": {}}'):
        (pack / "manifest.json").write_text(content, encoding="utf-8")
        model.use_pack(None)
        model.use_pack(pack)
        with pytest.raises(ModelUnavailable) as e:
            model.resolve_backend()
        assert str(pack) in str(e.value)


def test_a_complete_pack_is_accepted_without_reading_its_model_settings(tmp_path: Path) -> None:
    # start-up only checks that the pack is there; the settings are checked when it is loaded
    pack = _pack(tmp_path / "pack")
    model.use_pack(pack)
    assert model.resolve_backend() == ("onnx", str(pack))


def test_loading_a_pack_without_model_settings_names_the_problem(tmp_path: Path) -> None:
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    from privacy_gateway.engine.onnx_ner import OnnxNer

    pack = _pack(tmp_path / "pack", {"max_len": 384})
    with pytest.raises(ModelPackError, match="model setting"):
        OnnxNer(pack)
    model.use_pack(pack)
    with pytest.raises(ModelUnavailable) as e:
        model.get_model()
    assert str(pack) in str(e.value) and not model.is_loaded()


# ---------------------------------------------------------------- the messages
def test_no_pack_message_recommends_the_pack_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "BACKEND", "onnx")
    with pytest.raises(ModelUnavailable, match="pack install") as e:
        model.resolve_backend()
    assert "docs/component/model-packs.md" in str(e.value)


def test_no_model_at_all_message_gives_both_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.util

    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a, **k: None)
    with pytest.raises(ModelUnavailable) as e:
        model.resolve_backend()
    text = str(e.value)
    assert text.index("pack install") < text.index("[torch]")  # the pack comes first
    assert "docs/component/model-packs.md" in text
    assert "https://download.pytorch.org/whl/cpu" in text


def test_unknown_backend_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "BACKEND", "gpu")
    with pytest.raises(ValueError, match="gpu"):
        model.resolve_backend()


@pytest.mark.parametrize(
    ("env", "want"),
    [
        ({"PG_MODEL_BACKEND": "onnx", "PII_MODEL_BACKEND": "torch"}, "onnx"),
        ({"PII_MODEL_BACKEND": "torch"}, "torch"),
        ({}, "auto"),
    ],
)
def test_backend_is_read_from_the_pg_name_first(env: dict[str, str], want: str) -> None:
    import os

    clean = {k: v for k, v in os.environ.items() if k not in ("PG_MODEL_BACKEND", "PII_MODEL_BACKEND")}
    code = "from privacy_gateway.engine import model\nprint(model.BACKEND)\n"
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env={**clean, **env}
    )
    assert out.returncode == 0, out.stderr[-1500:]
    assert out.stdout.strip() == want


# ---------------------------------------------------------------- one pack per process
def test_the_same_pack_again_keeps_the_loaded_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pack = _pack(tmp_path / "pack")
    model.use_pack(pack)
    loaded = object()
    monkeypatch.setattr(model, "_model", loaded)
    monkeypatch.setattr(model, "_loaded_pack", str(pack))
    model.use_pack(pack)
    model.use_pack(str(pack))
    model.use_pack(tmp_path / "pack" / ".." / "pack")  # the same folder written another way
    assert model._model is loaded and model.is_loaded()


def test_a_second_different_pack_while_a_model_is_loaded_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _pack(tmp_path / "first"), _pack(tmp_path / "second")
    model.use_pack(first)
    loaded = object()
    monkeypatch.setattr(model, "_model", loaded)
    monkeypatch.setattr(model, "_loaded_pack", str(first))
    with pytest.raises(ModelPackConflict, match="one model pack per process") as e:
        model.use_pack(second)
    assert isinstance(e.value, ModelUnavailable)
    assert model._model is loaded and model._pack_override == str(first)  # nothing changed


def test_a_pack_cannot_replace_a_model_loaded_another_way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "_model", object())  # loaded without a pack (the PyTorch route)
    with pytest.raises(ModelPackConflict):
        model.use_pack(_pack(tmp_path / "pack"))


def test_a_different_pack_is_fine_while_nothing_is_loaded(tmp_path: Path) -> None:
    first, second = _pack(tmp_path / "first"), _pack(tmp_path / "second")
    model.use_pack(first)
    model.use_pack(second)
    assert model.resolve_backend() == ("onnx", str(second))


def test_use_pack_none_always_resets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _pack(tmp_path / "first"), _pack(tmp_path / "second")
    model.use_pack(first)
    monkeypatch.setattr(model, "_model", object())
    monkeypatch.setattr(model, "_loaded_pack", str(first))
    model.use_pack(None)
    assert model._pack_override is None and not model.is_loaded()
    model.use_pack(second)  # after a reset another pack may be chosen
    assert model.resolve_backend() == ("onnx", str(second))


def test_the_torch_load_does_not_leak_library_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    """The gliner load is noisy (deprecation and tokenizer warnings); none of it reaches the caller."""
    import importlib.util
    import types

    class FakeGLiNER:
        @classmethod
        def from_pretrained(cls, model_id: str) -> FakeGLiNER:
            warnings.warn("a library deprecation notice", DeprecationWarning, stacklevel=1)
            warnings.warn("a tokenizer notice", UserWarning, stacklevel=1)
            return cls()

        def eval(self) -> None:
            warnings.warn("another notice", FutureWarning, stacklevel=1)

    fake_module = types.ModuleType("gliner")
    fake_module.GLiNER = FakeGLiNER  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "gliner", fake_module)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a, **k: object())
    monkeypatch.setattr(model, "BACKEND", "torch")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        loaded = model.get_model()
    assert isinstance(loaded, FakeGLiNER)
    assert caught == []
