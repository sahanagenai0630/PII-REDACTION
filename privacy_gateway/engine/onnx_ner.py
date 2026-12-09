"""GLiNER span model on ONNX Runtime, without PyTorch, transformers or the gliner package.

Needs only numpy, onnxruntime and tokenizers, so it installs the same way on Linux and Windows and
is the path a packaged component uses. It reads a *model pack*: a folder with

    manifest.json    name, version, source model, the model's settings and a SHA-256 for each file
    model.onnx       the exported network (scripts/build_model_pack.py makes it)
    tokenizer.json   the subword tokenizer

`OnnxNer.predict_entities` has the same signature and output as `gliner.GLiNER.predict_entities` for
the one case this project uses (flat NER, one text at a time), so privacy_gateway/engine/model.py can use either.
Replacing the model later means shipping a new pack; nothing here names GLiNER's weights.

The pre- and post-processing below repeat what gliner 0.2.30 does for a uni-encoder span model
("markerV0", first-subtoken pooling): the same word splitter, prompt, word mask, span grid and greedy
overlap removal. tests/unit/test_onnx_ner.py holds the two against each other.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import numpy as np

from privacy_gateway.engine.pack_format import MANIFEST, ModelPackError, read_manifest, sha256_file

__all__ = ["MANIFEST", "ModelPackError", "OnnxNer", "read_manifest", "sha256_file"]

# The onnxruntime binary contains a usage-telemetry client (its endpoint is in the shared library). This
# component must make no network connection of its own, so telemetry is switched off before onnxruntime
# is first imported (it is only imported inside OnnxNer.__init__, below). setdefault: an operator who
# sets the variable keeps their value. scripts/check_no_egress.sh watches the sockets to confirm.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

_WORDS = re.compile(r"\w+(?:[-_]\w+)*|\S")  # gliner's WhitespaceTokenSplitter


class OnnxNer:
    """One loaded model pack. Thread-safe for inference (ONNX Runtime sessions are)."""

    def __init__(self, pack_dir: str | Path, verify: bool = True, threads: int | None = None) -> None:
        import onnxruntime as ort  # type: ignore[import-untyped]
        from tokenizers import Tokenizer  # type: ignore[import-untyped]

        disable = getattr(ort, "disable_telemetry_events", None)
        if callable(disable):
            disable()  # belt and braces with ORT_DISABLE_TELEMETRY above

        pack = Path(pack_dir)
        self.manifest = read_manifest(pack, verify=verify)
        m = self.manifest.get("model")
        try:
            if not isinstance(m, dict):
                raise KeyError("model")
            self.max_len = int(m["max_len"])
            self.max_width = int(m["max_width"])
            self.ent_token = str(m["ent_token"])
            self.sep_token = str(m["sep_token"])
            max_tokens = m.get("max_subword_tokens")  # None: no cut, as the source tokenizer has no limit
            max_tokens = int(max_tokens) if max_tokens else None
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelPackError(
                f"model pack {pack} has a missing or invalid model setting in its manifest ({exc}): "
                "max_len, max_width, ent_token and sep_token are required"
            ) from None
        if self.max_len < 1 or self.max_width < 1:
            raise ModelPackError(f"model pack {pack} has a model setting below 1 in its manifest")

        self.tokenizer = Tokenizer.from_file(str(pack / "tokenizer.json"))
        self.tokenizer.no_padding()
        if max_tokens:
            self.tokenizer.enable_truncation(max_length=max_tokens)
        else:
            self.tokenizer.no_truncation()

        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(pack / "model.onnx"), opts, providers=["CPUExecutionProvider"])

    @staticmethod
    def split_words(text: str) -> list[tuple[str, int, int]]:
        return [(m.group(), m.start(), m.end()) for m in _WORDS.finditer(text)]

    def _scores(self, words: list[str], labels: list[str]) -> np.ndarray:
        """Sigmoid scores of shape (words, max_width, labels)."""
        prompt: list[str] = []
        for label in labels:
            prompt += [self.ent_token, label]
        prompt.append(self.sep_token)
        enc = self.tokenizer.encode(prompt + words, is_pretokenized=True)

        skip = len(prompt)
        words_mask: list[int] = []
        prev: int | None = None
        for wid in enc.word_ids:
            first = wid is not None and wid != prev
            words_mask.append(wid - skip + 1 if first and wid is not None and wid >= skip else 0)
            prev = wid

        n = len(words)
        starts = np.repeat(np.arange(n, dtype=np.int64), self.max_width)
        ends = starts + np.tile(np.arange(self.max_width, dtype=np.int64), n)
        feeds = {
            "input_ids": np.asarray([enc.ids], dtype=np.int64),
            "attention_mask": np.asarray([enc.attention_mask], dtype=np.int64),
            "words_mask": np.asarray([words_mask], dtype=np.int64),
            "text_lengths": np.asarray([[n]], dtype=np.int64),
            "span_idx": np.stack([starts, ends], axis=1)[None, :, :],
            "span_mask": (ends <= n - 1)[None, :],
        }
        logits = np.asarray(self.session.run(["logits"], feeds)[0][0], dtype=np.float64)
        scores: np.ndarray = 1.0 / (1.0 + np.exp(-logits))
        return scores

    def predict_entities(
        self, text: str, labels: list[str], threshold: float = 0.5, flat_ner: bool = True
    ) -> list[dict[str, Any]]:
        if not flat_ner:
            raise NotImplementedError("only flat NER is implemented")
        labels = list(dict.fromkeys(labels))
        split = self.split_words(text)
        if len(split) > self.max_len:
            # Never cut silently: the words past the window would not be looked at, and whatever personal
            # detail they hold would pass as "nothing found". The caller splits (engine/model.py: _window).
            raise ValueError(
                f"text has {len(split)} words, more than this model reads at once ({self.max_len}): "
                "split it before calling predict_entities"
            )
        if not split or not labels:
            return []
        probs = self._scores([w for w, _, _ in split], labels)
        n = len(split)

        cand: list[tuple[float, int, int, int]] = []  # score, first word, last word, label index
        for s, k, c in zip(*np.nonzero(probs > threshold), strict=True):
            if s + k + 1 <= n:
                cand.append((float(probs[s, k, c]), int(s), int(s + k), int(c)))
        cand.sort(key=lambda x: -x[0])  # stable: equal scores keep (start, width, label) order, as gliner does

        kept: list[tuple[float, int, int, int]] = []
        for item in cand:
            _, s, e, _ = item
            if all(s > ke or ks > e for _, ks, ke, _ in kept):
                kept.append(item)
        kept.sort(key=lambda x: x[1])

        out = []
        for score, s, e, c in kept:
            start, end = split[s][1], split[e][2]
            out.append({"start": start, "end": end, "text": text[start:end], "label": labels[c], "score": score})
        return out
