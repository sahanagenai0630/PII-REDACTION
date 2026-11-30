"""The three compared systems and the span merger.

A  rules only
B  model only (GLiNER)
C  hybrid: rules for structured IDs, model for names/addresses/DOB, merged;
   model spans for IDs are kept where no rule fired (catches OCR-noisy IDs).
"""

from __future__ import annotations

import re
import time

from contracts.entities import MASKED, EntityType
from contracts.span import Lang, Source, Span
from pipeline import model as model_det
from pipeline import rules
from pipeline.normalise import normalise
from pipeline.rules import RawSpan

CONTEXT_TYPES = {"NAME", "ADDRESS", "DOB"}
SYSTEMS = ("A", "B", "C", "D")


def _priority(s: RawSpan, system: str) -> tuple[int, int]:
    length = s.end - s.start
    if system == "C":
        if s.source == "rule" and s.type not in CONTEXT_TYPES:
            rank = 4 if s.validated else 3
        elif s.source == "model" and s.type in CONTEXT_TYPES:
            rank = 2
        else:
            rank = 1
    else:
        rank = 2 if s.validated else 1
    return (rank, length)


def merge(spans: list[RawSpan], system: str) -> list[RawSpan]:
    """Greedy: highest priority first, then longest; drop anything overlapping a kept span.

    For context entities in system C, a rule span that overlaps a kept model span of the same
    type extends it (union), so a partial model name + cue-based rule name still mask fully.
    """
    kept: list[RawSpan] = []
    for s in sorted(spans, key=lambda x: _priority(x, system), reverse=True):
        clash = [k for k in kept if s.start < k.end and k.start < s.end]
        if not clash:
            kept.append(s)
        elif system == "C" and s.type in CONTEXT_TYPES:
            for k in clash:
                if k.type == s.type:
                    k.start, k.end = min(k.start, s.start), max(k.end, s.end)
    kept.sort(key=lambda x: x.start)
    # a union can create new overlaps; collapse them
    out: list[RawSpan] = []
    for s in kept:
        if out and s.start < out[-1].end:
            out[-1].end = max(out[-1].end, s.end)
            continue
        out.append(s)
    return out


# Salutations / pronouns the model sometimes tags as a person. Filtered in the hybrid only (B stays raw).
NOT_A_NAME = {
    "sir",
    "madam",
    "sir/madam",
    "dear sir",
    "team",
    "customer",
    "customer care",
    "madame",
    "monsieur",
    "madame, monsieur",
    "damen und herren",
    "sehr geehrte damen und herren",
    "señores",
    "estimados señores",
    "महोदय",
    "मेरा",
    "मेरी",
    "मैं",
    "मुझसे",
    "आप",
    "ji",
    "sir ji",
    "bhai",
    "papa",
    "mera",
    "meri",
    "main",
    "hola",
    "hello",
    "hi",
    "bonjour",
    "hallo",
    "atención al cliente",
    "service client",
    "kundenservice",
    "मेरा नाम",
    "नमस्ते",
    "namaste",
}
MODEL_ID_MIN_SCORE = 0.6  # model-only structured IDs need more confidence in the hybrid (decoy reference numbers)

# In the hybrid, a model span typed as an ID with a fixed format must have that format (ignoring spaces
# and hyphens; PAN allows OCR look-alikes). The model labels ticket numbers ("SR12345678") and 12-digit
# transaction numbers as "PAN" (dev review, 30 Nov). Real IDs of these types are found by the rules,
# which also catch shape-only and OCR-noisy forms, so this only removes false alarms.
_ID_SHAPES: dict[str, re.Pattern[str]] = {
    "PAN": re.compile(r"[A-Za-z]{5}[0-9OolISB]{4}[A-Za-z]"),
    "AADHAAR": re.compile(r"[0-9]{12}"),
    "CARD": re.compile(r"[0-9]{13,19}"),
    "IBAN": re.compile(r"[A-Za-z]{2}[0-9]{2}[A-Za-z0-9]{11,30}"),
    "IFSC": re.compile(r"[A-Za-z]{4}0[A-Za-z0-9]{6}"),
}


def _has_id_shape(etype: str, text: str) -> bool:
    shape = _ID_SHAPES.get(etype)
    return shape is None or shape.fullmatch(re.sub(r"[\s\-]", "", text)) is not None


def _is_noise_name(text: str) -> bool:
    if len(text.strip()) < 3 or "\n" in text:
        return True
    t = " ".join(text.lower().replace(",", " , ").split()).replace(" , ", ", ")
    return t in NOT_A_NAME or all(w.strip(",.") in NOT_A_NAME for w in t.split())


def raw_detect(text: str, system: str, lang: str = "en", model_cache: list[RawSpan] | None = None) -> list[RawSpan]:
    if system == "D":  # C, then the local LLM checks the uncertain band (pipeline/escalate.py)
        from pipeline.escalate import escalate

        return escalate(text, raw_detect(text, "C", lang, model_cache))
    if system == "A":
        return merge(rules.detect(text, lang), "A")
    model_spans = model_cache if model_cache is not None else model_det.detect(text, lang)
    model_spans = [RawSpan(s.start, s.end, s.type, s.score, s.source, s.validated) for s in model_spans]
    if system == "B":
        return merge(model_spans, "B")
    rule_spans = rules.detect(text, lang)
    kept = []
    for s in model_spans:
        frag = text[s.start : s.end]
        if s.type == "NAME" and _is_noise_name(frag):
            continue
        if s.type not in CONTEXT_TYPES and s.type not in ("EMAIL", "UPI"):
            if not any(c.isdigit() for c in frag) or s.score < MODEL_ID_MIN_SCORE:
                continue
            if not _has_id_shape(s.type, frag):
                continue
        kept.append(s)
    model_spans = kept
    return merge(rule_spans + model_spans, "C")


def detect(text: str, system: str = "C", lang: str = "en") -> tuple[list[Span], float]:
    """Detect on normalised text; return contract Spans with offsets into the ORIGINAL text, and ms taken."""
    t0 = time.perf_counter()
    norm = normalise(text)
    raw = raw_detect(norm.text, system, lang)
    spans: list[Span] = []
    for r in raw:
        if r.type not in {t.value for t in MASKED}:
            continue
        s, e = norm.span(r.start, r.end)
        spans.append(
            Span(
                start=s,
                end=e,
                type=EntityType(r.type),
                text=text[s:e],
                source={"rule": Source.RULE, "llm": Source.LLM}.get(r.source, Source.MODEL),
                score=round(min(max(r.score, 0.0), 1.0), 3),
                lang=Lang(lang),
                validated=r.validated if r.source == "rule" else None,
            )
        )
    return spans, (time.perf_counter() - t0) * 1000


def guess_lang(text: str) -> str:
    """Tiny heuristic language guess for the demo (the dataset carries its own lang)."""
    if any("ऀ" <= c <= "ॿ" for c in text):
        return "hi"
    low = text.lower()
    scores = {
        "de": sum(w in low for w in (" ich ", " und ", " mit ", " sehr geehrte", " bitte ", "grüße", " meine ")),
        "fr": sum(w in low for w in (" je ", " et ", " mon ", " madame", " merci", "cordialement", " le ")),
        "es": sum(w in low for w in (" mi ", " y ", " estimad", " por favor", "atentamente", " el ", " cuenta ")),
        "hi-Latn": sum(w in low for w in (" mera ", " hai", " ko ", " ke ", " karein", " kar ", " meri ", " nahi")),
        "en": sum(w in low for w in (" the ", " my ", " and ", " please ", " dear ", " regards")),
    }
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "en"
