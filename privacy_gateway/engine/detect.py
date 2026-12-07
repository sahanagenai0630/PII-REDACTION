"""The three compared systems and the span merger.

A  rules only
B  model only (GLiNER)
C  hybrid: rules for structured IDs, model for names/addresses/DOB, merged;
   model spans for IDs are kept where no rule fired (catches OCR-noisy IDs).
"""

from __future__ import annotations

import re
import time

from privacy_gateway.contracts.entities import MASKED, EntityType
from privacy_gateway.contracts.span import Lang, Source, Span
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine import rules
from privacy_gateway.engine.normalise import normalise
from privacy_gateway.engine.rules import RawSpan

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

    In system C an overlapping lower-priority span is not just dropped, it extends the kept span (union):
    - context entities: a rule name overlapping a model name of the same type;
    - structured IDs: a model ID overlapping a rule ID. A rule often matches only part of an ID that is
      written with extra hyphens, a line break or look-alike letters; dropping the model's longer span
      left the rest of the ID visible (eval/robustness.py). The kept span keeps the rule's type.
    """
    kept: list[RawSpan] = []
    for s in sorted(spans, key=lambda x: _priority(x, system), reverse=True):
        clash = [k for k in kept if s.start < k.end and k.start < s.end]
        if not clash:
            kept.append(s)
        elif system == "C":
            for k in clash:
                same_context = s.type in CONTEXT_TYPES and k.type == s.type
                both_ids = s.type not in CONTEXT_TYPES and k.type not in CONTEXT_TYPES
                if same_context or both_ids:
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
# Words the model sometimes includes at the edge of an ID span ("PAN AKRPK4821M"). Stripped from model ID
# spans in the hybrid, so the union with a rule span does not swallow the label the LLM needs to read.
ID_CUE_WORDS = {
    "pan",
    "aadhaar",
    "aadhar",
    "adhar",
    "uid",
    "iban",
    "ifsc",
    "upi",
    "card",
    "account",
    "acct",
    "a/c",
    "no",
    "no.",
    "nr",
    "nr.",
    "n°",
    "number",
    "num",
    "id",
    "policy",
    "claim",
    "tel",
    "tel.",
    "phone",
    "mobile",
    "mob",
    "dni",
    "nie",
    "nir",
    "steuer-id",
    "idnr",
    "konto",
    "compte",
    "cuenta",
    "karte",
    "carte",
    "tarjeta",
    "is",
    "ending",
    "पैन",
    "आधार",
    "कार्ड",
    "खाता",
}
# Model-only structured IDs are kept in the hybrid down to the model's own threshold. 0.6 (the earlier value)
# dropped IDs written with extra hyphens, line breaks or look-alike letters, which score 0.40-0.49, so the
# hybrid did worse than the model alone (eval/robustness.py, 29 Nov). Dev cost: precision 98.1% -> 96.8%,
# all from masking order and reference numbers (fail closed: a masked order number is the cheaper mistake).
MODEL_ID_MIN_SCORE = 0.35


def _trim_id_cues(text: str, s: RawSpan) -> RawSpan:
    """Drop cue words and punctuation at the edges of a model ID span; never other letters of the ID."""
    start, end = s.start, s.end
    # leading words, one at a time, while each is a known cue word ("PAN", "account no.")
    while (m := re.match(r"\s*(\S+)\s+", text[start:end])) and m.group(1).lower().strip(":.,#") in ID_CUE_WORDS:
        start += m.end()
    while end > start and text[end - 1] in " ,.;:\n\t":
        end -= 1
    while start < end and text[start] in " ,.;:#\n\t":
        start += 1
    return RawSpan(start, end, s.type, s.score, s.source, s.validated) if end > start else s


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


# Cyrillic letters that look like Latin ones. Folded for the shape test only, so an ID written with
# look-alike letters to dodge the rules still counts as having the ID's shape (eval/robustness_adversarial.py).
_LOOKALIKE = str.maketrans("АВЕКМНОРСТХаеорсухіІ", "ABEKMHOPCTXaeopcyxiI")


# OCR and look-alike characters standing in for digits (O for 0, l for 1 ...), as the PAN shape already allows.
# Applied to the all-digit shapes, and to an IBAN's two check digits only (its country code is letters).
_DIGIT_LOOKALIKE = str.maketrans("OolIiSsB", "00111558")  # not D: "OD…" order numbers must not pass


def _has_id_shape(etype: str, text: str) -> bool:
    shape = _ID_SHAPES.get(etype)
    if shape is None:
        return True
    compact = re.sub(r"[\s\-]", "", text).translate(_LOOKALIKE)
    if shape.fullmatch(compact):
        return True
    if etype in ("AADHAAR", "CARD"):
        return shape.fullmatch(compact.translate(_DIGIT_LOOKALIKE)) is not None
    if etype == "IBAN":
        return shape.fullmatch(compact[:2] + compact[2:4].translate(_DIGIT_LOOKALIKE) + compact[4:]) is not None
    return False


def _is_noise_name(text: str) -> bool:
    if len(text.strip()) < 3 or "\n" in text:
        return True
    t = " ".join(text.lower().replace(",", " , ").split()).replace(" , ", ", ")
    return t in NOT_A_NAME or all(w.strip(",.") in NOT_A_NAME for w in t.split())


def raw_detect(text: str, system: str, lang: str = "en", model_cache: list[RawSpan] | None = None) -> list[RawSpan]:
    if system == "D":  # C, then the local LLM checks the uncertain band (privacy_gateway/engine/escalate.py)
        from privacy_gateway.engine.escalate import escalate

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
            # trim cue words first ("PAN AKRPK4821M"), then the remaining span must have the ID's shape
            s = _trim_id_cues(text, s)
            if not _has_id_shape(s.type, text[s.start : s.end]):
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
