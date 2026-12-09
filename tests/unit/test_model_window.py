"""The model reads every word of a text, however the text is punctuated.

The model's window is counted in words (384 for the shipped pack) and its splitter makes one word of
every punctuation mark. The detector cuts text by characters first (700), so 700 characters of commas,
one-letter words or list markers are more words than the window holds. The words past the window used
to be dropped without a sound: a name after a long list was never looked at, and the text was reported
clean. engine/model.py now cuts such a chunk again by words, and OnnxNer refuses an over-long text
instead of cutting it.

The fake model below records what it is given, so most checks need no model pack. All data is made up.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from privacy_gateway.engine import model

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
needs_pack = pytest.mark.skipif(not (PACK / "manifest.json").is_file(), reason="model pack not built")

NAME = "Meera Krishnan"
TAIL = f"Please send the card to {NAME}, 14 Lake View Road, Pune 411001."
LEADS = {
    "400 commas": ", " * 400,
    "440 one-letter words": "a " * 440,
    "200 list markers": "1. " * 200,
}


class RecordingModel:
    """Stands in for the model: records every text it is given and "finds" NAME wherever it appears.

    Like OnnxNer it refuses more words than its window, so a test fails loudly if the caller sends too many.
    """

    def __init__(self, max_len: int | None = 384) -> None:
        if max_len is not None:
            self.max_len = max_len
        self.limit = max_len or model.DEFAULT_MAX_WORDS
        self.seen: list[str] = []

    def predict_entities(self, text: str, labels: list[str], threshold: float, flat_ner: bool) -> list[dict[str, Any]]:
        words = model._WORDS.findall(text)
        if len(words) > self.limit:
            raise ValueError(f"{len(words)} words")
        self.seen.append(text)
        out = []
        at = text.find(NAME)
        while at >= 0:
            out.append({"start": at, "end": at + len(NAME), "text": NAME, "label": "person", "score": 0.99})
            at = text.find(NAME, at + 1)
        return out


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> RecordingModel:
    m = RecordingModel()
    monkeypatch.setattr(model, "_model", m)
    return m


def test_the_word_pattern_is_the_one_the_onnx_model_uses() -> None:
    from privacy_gateway.engine import onnx_ner

    assert model._WORDS.pattern == onnx_ner._WORDS.pattern
    assert model._WORDS.flags == onnx_ner._WORDS.flags


def test_importing_the_model_module_loads_no_numpy() -> None:
    code = "import sys\nimport privacy_gateway.engine.model\nprint('numpy' in sys.modules)\n"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-1500:]
    assert out.stdout.strip() == "False"


@pytest.mark.parametrize("lead", sorted(LEADS))
def test_text_after_a_long_run_of_short_words_reaches_the_model(lead: str, fake: RecordingModel) -> None:
    text = LEADS[lead] + TAIL
    assert len(model._WORDS.findall(text)) > 384  # more than one window: the case that used to be cut
    spans = model.detect(text, "en")
    assert any(NAME in seen for seen in fake.seen), "the words after the window never reached the model"
    assert all(len(model._WORDS.findall(seen)) <= 384 for seen in fake.seen)
    assert [(text[s.start : s.end], s.type) for s in spans] == [(NAME, "NAME")]  # right offset, reported once


def test_every_word_is_sent_and_neighbouring_pieces_share_sixteen_words() -> None:
    chunk = " ".join(f"w{i}" for i in range(1000))
    pieces = model._window(40, chunk, 384)
    words = [[int(w[1:]) for w in piece.split()] for _, piece in pieces]
    assert all(len(w) <= 384 for w in words)
    assert sorted({i for w in words for i in w}) == list(range(1000))
    for a, b in zip(words, words[1:], strict=False):
        assert a[-model.WINDOW_OVERLAP_WORDS :] == b[: model.WINDOW_OVERLAP_WORDS]
    assert all(chunk[off - 40 : off - 40 + len(piece)] == piece for off, piece in pieces)


def test_a_chunk_within_the_window_is_passed_on_untouched(fake: RecordingModel) -> None:
    exact = " ".join(["word"] * 384)
    assert model._window(7, exact, 384) == [(7, exact)]
    text = f"Dear team,\nplease write to {NAME} about the renewal.\n"
    model.detect(text, "en")
    assert fake.seen == [text]  # one call, the whole chunk, exactly as before


def test_a_span_found_in_the_shared_words_is_reported_once(fake: RecordingModel) -> None:
    lead = "a " * 372  # the name sits in the 16 words that two pieces share
    text = lead + NAME + " b" * 20  # 394 words in one chunk: two pieces, words 368 to 383 in both
    spans = model.detect(text, "en")
    assert sum(NAME in seen for seen in fake.seen) == 2
    assert [(s.start, s.end) for s in spans] == [(len(lead), len(lead) + len(NAME))]


def test_the_window_is_read_from_the_loaded_model(monkeypatch: pytest.MonkeyPatch) -> None:
    small = RecordingModel(max_len=50)
    monkeypatch.setattr(model, "_model", small)
    text = "a " * 120 + TAIL
    model.detect(text, "en")
    assert len(small.seen) > 2 and any(NAME in seen for seen in small.seen)

    silent = RecordingModel(max_len=None)  # a model that does not say (the gliner object): 384 is assumed
    monkeypatch.setattr(model, "_model", silent)
    model.detect(", " * 400 + TAIL, "en")
    assert any(NAME in seen for seen in silent.seen)


def test_onnx_model_refuses_more_words_than_its_window() -> None:
    from privacy_gateway.engine.onnx_ner import OnnxNer

    ner = OnnxNer.__new__(OnnxNer)  # no pack needed: the check comes before the model is used
    ner.max_len = 384
    with pytest.raises(ValueError, match="385 words"):
        ner.predict_entities("a " * 385, ["person"], threshold=0.35)
    assert ner.predict_entities("", ["person"], threshold=0.35) == []


@needs_pack
def test_name_and_address_after_400_commas_are_masked() -> None:
    code = (
        "import json, sys\n"
        "from privacy_gateway.engine.detect import detect\n"
        "text = sys.argv[1]\n"
        "spans, _ = detect(text, 'C', 'en')\n"
        "print(json.dumps([[s.start, s.end] for s in spans]))\n"
    )
    text = LEADS["400 commas"] + TAIL
    env = {**os.environ, "PII_MODEL_PACK": str(PACK), "HF_HUB_OFFLINE": "1"}
    env.pop("PG_MODEL_BACKEND", None)
    env.pop("PII_MODEL_BACKEND", None)
    out = subprocess.run(
        [sys.executable, "-c", code, text], cwd=ROOT, capture_output=True, text=True, timeout=300, env=env
    )
    assert out.returncode == 0, out.stderr[-2000:]
    masked = [False] * len(text)
    for start, end in json.loads(out.stdout.strip().splitlines()[-1]):
        masked[start:end] = [True] * (end - start)
    for secret in (NAME, "14 Lake View Road", "Pune 411001"):
        at = text.index(secret)
        assert all(masked[at : at + len(secret)]), f"still visible after 400 commas: {secret}"
    assert not any(masked[: len(LEADS["400 commas"])])  # and the commas are left alone
