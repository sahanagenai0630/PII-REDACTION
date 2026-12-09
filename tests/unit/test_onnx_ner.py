"""The PyTorch-free detector (privacy_gateway/engine/onnx_ner.py) and its model pack.

The checks that need the 580 MB pack are skipped when models/packs/ has not been built
(scripts/build_model_pack.py). Agreement with the PyTorch model over a whole split is measured by
scripts/compare_model_packs.py, not here.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from privacy_gateway.engine import onnx_ner
from privacy_gateway.engine.onnx_ner import ModelPackError, OnnxNer, read_manifest, sha256_file

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
needs_pack = pytest.mark.skipif(not (PACK / "manifest.json").is_file(), reason="model pack not built")


def _fake_pack(tmp_path: Path) -> Path:
    (tmp_path / "model.onnx").write_bytes(b"not a real model")
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    manifest = {
        "format": "privacy-gateway-model-pack/1",
        "model": {},
        "files": {f: {"sha256": sha256_file(tmp_path / f)} for f in ("model.onnx", "tokenizer.json")},
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def test_words_are_split_like_gliner_with_offsets() -> None:
    text = "Mrs Anna-Lena Müller, born 03.04.1988"
    words = OnnxNer.split_words(text)
    assert [w for w, _, _ in words] == ["Mrs", "Anna-Lena", "Müller", ",", "born", "03", ".", "04", ".", "1988"]
    assert all(text[s:e] == w for w, s, e in words)


def test_manifest_accepts_an_intact_pack(tmp_path: Path) -> None:
    assert read_manifest(_fake_pack(tmp_path))["format"] == "privacy-gateway-model-pack/1"


def test_a_changed_file_is_refused(tmp_path: Path) -> None:
    pack = _fake_pack(tmp_path)
    (pack / "model.onnx").write_bytes(b"swapped")
    with pytest.raises(ModelPackError, match="does not match"):
        read_manifest(pack)


def test_a_missing_file_or_manifest_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ModelPackError, match="no manifest"):
        read_manifest(tmp_path)
    pack = _fake_pack(tmp_path)
    (pack / "tokenizer.json").unlink()
    with pytest.raises(ModelPackError, match="missing"):
        read_manifest(pack)


def test_an_unknown_pack_format_is_refused(tmp_path: Path) -> None:
    pack = _fake_pack(tmp_path)
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    manifest["format"] = "something-else/9"
    (pack / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ModelPackError, match="unknown model pack format"):
        read_manifest(pack)


def test_the_module_does_not_name_the_heavy_libraries() -> None:
    source = Path(onnx_ner.__file__).read_text(encoding="utf-8")
    for heavy in (
        "import torch",
        "from torch",
        "import gliner",
        "from gliner",
        "import transformers",
        "from transformers",
    ):
        assert heavy not in source


@needs_pack
def test_detects_a_made_up_person_without_loading_pytorch() -> None:
    code = (
        "import sys, json\n"
        "from privacy_gateway.engine.onnx_ner import OnnxNer\n"
        f"m = OnnxNer({str(PACK)!r})\n"
        "text = 'Please call Eleanor Whitfield on 07700 900123 about her claim.'\n"
        "ents = m.predict_entities(text, ['person', 'phone number'], threshold=0.35)\n"
        "heavy = [x for x in ('torch', 'gliner', 'transformers') if x in sys.modules]\n"
        "print(json.dumps({'ents': ents, 'heavy': heavy}))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["heavy"] == []
    found = {(e["label"], e["text"]) for e in result["ents"]}
    assert ("person", "Eleanor Whitfield") in found
    assert any(label == "phone number" for label, _ in found)
    assert all(0.35 < e["score"] <= 1.0 for e in result["ents"])


def test_a_pack_without_its_model_settings_is_refused_when_loaded(tmp_path: Path) -> None:
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    with pytest.raises(ModelPackError, match="model setting"):
        OnnxNer(_fake_pack(tmp_path))  # "model": {} has no max_len, max_width, ent_token, sep_token


def test_more_words_than_the_window_is_an_error_not_a_silent_cut() -> None:
    ner = OnnxNer.__new__(OnnxNer)  # the check runs before the model is touched, so no pack is needed
    ner.max_len = 4
    with pytest.raises(ValueError, match="5 words"):
        ner.predict_entities("one two three four five", ["person"], threshold=0.35)


def test_importing_the_module_switches_onnxruntime_telemetry_off() -> None:
    import os

    assert os.environ.get("ORT_DISABLE_TELEMETRY")  # set by the import above unless the operator set it
