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
from typing import Any

from pipeline.rules import RawSpan

MODEL_ID = os.environ.get("PII_MODEL_ID", "urchade/gliner_multi_pii-v1")
THRESHOLD = float(os.environ.get("PII_MODEL_THRESHOLD", "0.35"))
CHUNK_CHARS = 700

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


def get_model() -> Any:
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from gliner import GLiNER  # type: ignore[import-untyped]

                _model = GLiNER.from_pretrained(MODEL_ID)
                _model.eval()
    return _model


def is_loaded() -> bool:
    return _model is not None


def _chunks(text: str) -> list[tuple[int, str]]:
    """Split on line boundaries into chunks of at most ~CHUNK_CHARS (GLiNER has a 384-token window)."""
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


def detect(text: str, lang: str = "en", threshold: float | None = None) -> list[RawSpan]:
    model = get_model()
    thr = THRESHOLD if threshold is None else threshold
    out: list[RawSpan] = []
    for off, chunk in _chunks(text):
        if not chunk.strip():
            continue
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
                out.append(RawSpan(s, e, etype, float(ent["score"]), source="model"))
    return out
