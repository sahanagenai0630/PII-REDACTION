"""System B: small local model — GLiNER multilingual PII (urchade/gliner_multi_pii-v1).

~300M parameters (mDeBERTa-v3 backbone), Apache-2.0, runs CPU-only. Zero-shot:
we pass natural-language labels and map them to our entity types. The model is
loaded once from the local Hugging Face cache; set HF_HUB_OFFLINE=1 to make sure
it never reaches the network at runtime.
"""

from __future__ import annotations

import os
import re
import threading
import warnings
from pathlib import Path
from typing import Any

from privacy_gateway.engine import pack_format
from privacy_gateway.engine.rules import RawSpan
from privacy_gateway.errors import PrivacyGatewayError

MODEL_ID = os.environ.get("PII_MODEL_ID", "urchade/gliner_multi_pii-v1")
THRESHOLD = float(os.environ.get("PII_MODEL_THRESHOLD", "0.35"))
# Which runtime loads the model:
#   "onnx"   a model pack on ONNX Runtime, no PyTorch (privacy_gateway/engine/onnx_ner.py). The pack is
#            the one given to use_pack(), else PG_MODEL_PACK (older name PII_MODEL_PACK), else the installed one (privacy_gateway/packs.py).
#   "torch"  the gliner package and the Hugging Face checkpoint MODEL_ID (the evaluated original).
#   "auto"   onnx when a pack can be found, otherwise torch when gliner is installed. The default.
# On the dev split the fp16 pack and torch give the same spans on every letter (scripts/compare_model_packs.py).
# PG_MODEL_BACKEND is the name the component uses; PII_MODEL_BACKEND is the older name and still works.
BACKEND = os.environ.get("PG_MODEL_BACKEND") or os.environ.get("PII_MODEL_BACKEND") or "auto"
CHUNK_CHARS = 700
# The model reads at most this many words at once (its training window). Used when the loaded model does
# not say; a model pack carries its own value (manifest "max_len", read by OnnxNer).
DEFAULT_MAX_WORDS = 384
# Words shared by two neighbouring pieces of an over-long chunk. The model's longest span is 12 words, so
# with 16 every possible span lies whole inside at least one piece.
WINDOW_OVERLAP_WORDS = 16
# The model's word splitter. A copy of onnx_ner._WORDS (gliner's WhitespaceTokenSplitter), kept here so
# that importing this module still loads no numpy; tests/unit/test_model_window.py holds the two equal.
_WORDS = re.compile(r"\w+(?:[-_]\w+)*|\S")

INDIA_LANGS = {"en", "hi", "hi-Latn"}

LABELS = [
    "person",
    "address",
    "date of birth",
    "phone number",
    "email",
    "credit card number",
    "iban",
    "bank account number",
    "tax identification number",
    "national id number",
    "aadhaar number",
    "pan number",
    "insurance policy number",
    "claim number",
    "ifsc code",
    "upi id",
]


def _map_label(label: str, lang: str) -> str | None:
    india = lang in INDIA_LANGS
    national = {"de": "DE_TAXID", "fr": "FR_NIR", "es": "ES_DNI"}.get(lang, "AADHAAR")
    return {
        "person": "NAME",
        "address": "ADDRESS",
        "date of birth": "DOB",
        "phone number": "PHONE_IN" if india else "PHONE_EU",
        "email": "EMAIL",
        "credit card number": "CARD",
        "iban": "IBAN",
        "bank account number": "ACCOUNT_NO",
        "tax identification number": "PAN" if india else national,
        "national id number": national,
        "aadhaar number": "AADHAAR",
        "pan number": "PAN",
        "insurance policy number": "POLICY_NO",
        "claim number": "CLAIM_NO",
        "ifsc code": "IFSC",
        "upi id": "UPI",
    }.get(label)


_HONORIFIC_EDGE = re.compile(
    r"^(?:(?:Mr|Mrs|Ms|Dr|Shri|Smt|Sri|Herr|Frau|M|Mme|Sr|Sra|D)\.?\s+|श्री\s+|श्रीमती\s+|डॉ\.\s+)|\s+(?:ji|जी)$"
)

_model = None
_lock = threading.Lock()
_pack_override: str | None = None
_loaded_pack: str | None = None  # the pack folder the loaded model came from (None: nothing loaded, or torch)

MODEL_PACK_DOCS = "docs/component/model-packs.md"


class ModelUnavailable(RuntimeError, PrivacyGatewayError):
    """No detector model can be loaded: no usable model pack was found and gliner is not importable."""


class ModelPackConflict(ModelUnavailable):
    """A second, different model pack was asked for while one is loaded. One model pack per process."""


def _same_path(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


def use_pack(pack_dir: str | os.PathLike[str] | None) -> None:
    """Use this model pack from now on (None: back to the environment and the installed pack).

    One model pack per process. Asking again for the pack already in use changes nothing and keeps the
    loaded model. Asking for a different pack while a model is loaded raises ModelPackConflict: silently
    swapping the detector under a running gateway would change what is masked half way through. To switch
    on purpose, call use_pack(None) first; it always resets and unloads the model.
    """
    global _model, _pack_override, _loaded_pack
    with _lock:
        if pack_dir is None:
            _pack_override = None
            _model = None
            _loaded_pack = None
            return
        wanted = os.fspath(pack_dir)
        if _model is not None:
            in_use = _loaded_pack or _pack_override
            if in_use is None or not _same_path(in_use, wanted):
                raise ModelPackConflict(
                    f"one model pack per process: a model is already loaded from {in_use or MODEL_ID} and "
                    f"{wanted} was asked for. Use one pack for every Gateway in this process, or call "
                    "privacy_gateway.engine.model.use_pack(None) first to unload the model."
                )
            _pack_override = wanted  # the pack already loaded: keep the model
            return
        _pack_override = wanted


def pack_override() -> str | None:
    """The pack given to use_pack(), or None when the environment and the installed pack decide."""
    return _pack_override


def restore_pack_override(previous: str | None) -> None:
    """Put back an earlier value of pack_override() after a pack that turned out to be unusable.

    Unlike use_pack(None) this never unloads a model: it only undoes the choice.
    """
    global _pack_override
    with _lock:
        _pack_override = previous


def _ner_runtime_missing() -> list[str]:
    """The modules a model pack needs that are not installed (the wheel's [ner] extra)."""
    import importlib.util

    return [name for name in ("numpy", "onnxruntime", "tokenizers") if importlib.util.find_spec(name) is None]


def _pack_dir() -> str | None:
    if _pack_override:
        return _pack_override
    from privacy_gateway import packs

    found = packs.find_pack()
    return str(found) if found else None


def _check_pack(pack: str) -> None:
    """Raise ModelUnavailable, naming the folder, when `pack` cannot be a model pack.

    A quick check for start-up: the manifest must read and name a known format, and model.onnx and
    tokenizer.json must be there. The SHA-256 check of the files (slow on 600 MB) and the model settings
    are checked when the pack is loaded (OnnxNer). Without this a wrong PG_MODEL_PACK was only noticed
    on the first request.
    """
    folder = Path(pack)
    try:
        pack_format.read_manifest(folder, verify=False)
        missing = [name for name in ("model.onnx", "tokenizer.json") if not (folder / name).is_file()]
        if missing:
            raise pack_format.ModelPackError(f"model pack file missing: {', '.join(missing)}")
    except (pack_format.ModelPackError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        reason = str(exc) if isinstance(exc, pack_format.ModelPackError) else f"{type(exc).__name__} reading it"
        raise ModelUnavailable(
            f"the model pack at {pack} cannot be used ({reason}). Point PG_MODEL_PACK or model_pack at a "
            "folder with manifest.json, model.onnx and tokenizer.json, or run "
            f"`privacy-gateway pack install <pack folder or archive>`. See {MODEL_PACK_DOCS}."
        ) from None


def resolve_backend() -> tuple[str, str | None]:
    """(backend, pack folder or None) that get_model() would load, without loading anything.

    A pack that was chosen but cannot be used raises ModelUnavailable here, at start, also under "auto":
    falling back to another model than the one that was configured would be a silent change of detector.
    """
    if BACKEND not in ("auto", "onnx", "torch"):
        raise ValueError(f"unknown PG_MODEL_BACKEND / PII_MODEL_BACKEND {BACKEND!r}: use auto, onnx or torch")
    if BACKEND in ("auto", "onnx"):
        pack = _pack_dir()
        if pack:
            _check_pack(pack)
            missing = _ner_runtime_missing()
            if missing:
                raise ModelUnavailable(
                    f"a model pack was found at {pack}, but the libraries that run it are not installed "
                    f"({', '.join(missing)}). Install the wheel with its [ner] extra: "
                    '`pip install "privacy_gateway-<version>-py3-none-any.whl[ner]"`. '
                    f"See {MODEL_PACK_DOCS}."
                )
            return "onnx", pack
        if BACKEND == "onnx":
            raise ModelUnavailable(
                "the model backend is set to onnx but no model pack was found: set PG_MODEL_PACK to a pack "
                f"folder or run `privacy-gateway pack install <pack folder or archive>`. See {MODEL_PACK_DOCS}."
            )
    import importlib.util

    if importlib.util.find_spec("gliner") is None:
        raise ModelUnavailable(
            "no detector model was found. Recommended: a model pack, which needs no PyTorch: "
            'install the wheel with its [ner] extra (`pip install "privacy_gateway-<version>-py3-none-any.whl[ner]"`), then `privacy-gateway pack install <pack folder or archive>` '
            f"(see {MODEL_PACK_DOCS}). Alternative, the PyTorch route: "
            '`pip install "privacy_gateway-<version>-py3-none-any.whl[torch]" --extra-index-url https://download.pytorch.org/whl/cpu` '
            "(the CPU build; the default index pulls the much larger CUDA build)."
        )
    return "torch", None


def get_model() -> Any:
    global _model, _loaded_pack
    if _model is None:
        with _lock:
            if _model is None:
                backend, pack = resolve_backend()
                if backend == "onnx":
                    from privacy_gateway.engine.onnx_ner import OnnxNer

                    assert pack is not None
                    try:
                        loaded: Any = OnnxNer(pack)
                    except pack_format.ModelPackError as exc:
                        raise ModelUnavailable(
                            f"the model pack at {pack} cannot be used ({exc}). See {MODEL_PACK_DOCS}."
                        ) from None
                    _loaded_pack = pack
                    _model = loaded
                else:
                    # gliner and transformers print deprecation and tokenizer warnings on every load;
                    # none of them is about this component, and none carries text being checked.
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        from gliner import GLiNER  # type: ignore[import-untyped]

                        loaded = GLiNER.from_pretrained(MODEL_ID)
                        loaded.eval()
                    _loaded_pack = None
                    _model = loaded
    return _model


def is_loaded() -> bool:
    return _model is not None


def _chunks(text: str) -> list[tuple[int, str]]:
    """Split on line boundaries into chunks of at most ~CHUNK_CHARS (GLiNER has a 384-word window).

    Characters are only a first cut: detect() counts the words of each chunk and cuts again (_window).
    """
    chunks: list[tuple[int, str]] = []
    start = 0
    cur_start, cur = 0, ""
    for line in text.splitlines(keepends=True):
        if cur and len(cur) + len(line) > CHUNK_CHARS:
            chunks.append((cur_start, cur))
            cur_start, cur = start, ""
        cur += line
        start += len(line)
    if cur:
        chunks.append((cur_start, cur))
    # very long single lines: hard split on sentence ends
    out: list[tuple[int, str]] = []
    for off, c in chunks:
        while len(c) > CHUNK_CHARS * 1.5:
            cut = c.rfind(". ", 0, CHUNK_CHARS) + 1 or CHUNK_CHARS
            out.append((off, c[:cut]))
            off, c = off + cut, c[cut:]
        out.append((off, c))
    return out


def _max_words(model: Any) -> int:
    """How many words the loaded model reads at once: its own value when it has one, else the default."""
    limit = getattr(model, "max_len", None)
    return limit if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else DEFAULT_MAX_WORDS


def _window(off: int, chunk: str, max_words: int) -> list[tuple[int, str]]:
    """Cut a chunk that has more words than the model reads into overlapping pieces that each fit.

    _chunks() limits characters, but the model's window is counted in words, and its splitter makes one
    word of every punctuation mark: 700 characters of ", , , ," or of one-letter words are far more than
    384 words. The model used to read the first 384 and silently ignore the rest, so a name after a long
    list was never looked at. A chunk at or under the limit is returned as it is (one piece, the same
    text and offset as before), which is every chunk of ordinary prose.
    """
    words = [m.span() for m in _WORDS.finditer(chunk)]
    if len(words) <= max_words:
        return [(off, chunk)]
    step = max(1, max_words - min(WINDOW_OVERLAP_WORDS, max_words - 1))
    pieces: list[tuple[int, str]] = []
    for first in range(0, len(words), step):
        group = words[first : first + max_words]
        start, end = group[0][0], group[-1][1]
        pieces.append((off + start, chunk[start:end]))
        if first + max_words >= len(words):
            break
    return pieces


def detect(text: str, lang: str = "en", threshold: float | None = None) -> list[RawSpan]:
    model = get_model()
    thr = THRESHOLD if threshold is None else threshold
    max_words = _max_words(model)
    out: list[RawSpan] = []
    seen: set[tuple[int, int, str]] = set()
    pieces: list[tuple[int, str, bool]] = []
    for chunk_off, chunk in _chunks(text):
        if not chunk.strip():
            continue
        windows = _window(chunk_off, chunk, max_words)
        pieces.extend((o, c, len(windows) > 1) for o, c in windows)
    for off, chunk, overlapping in pieces:
        for ent in model.predict_entities(chunk, LABELS, threshold=thr, flat_ner=True):
            etype = _map_label(ent["label"], lang)
            if etype is None:
                continue
            s, e = off + ent["start"], off + ent["end"]
            if etype == "NAME":
                m = _HONORIFIC_EDGE.search(text[s:e])
                while m:
                    if m.start() == 0:
                        s += m.end()
                    else:
                        e = s + m.start()
                    m = _HONORIFIC_EDGE.search(text[s:e]) if e > s else None
            while s < e and text[s] in " ,.;:\n":
                s += 1
            while e > s and text[e - 1] in " ,.;:\n":
                e -= 1
            if e > s:
                if overlapping:  # the shared words of two pieces give the same span twice: keep the first
                    if (s, e, etype) in seen:
                        continue
                    seen.add((s, e, etype))
                out.append(RawSpan(s, e, etype, float(ent["score"]), source="model"))
    return out
