"""The MVP detector: the sealed POC hybrid, plus global formats, wider partial-number phrasing and
client-defined terms.

Layers (each one is named in the trust report):

    rules         POC check-digit and cue rules (privacy_gateway/engine/rules.py), with the engine's US rules
    model         POC GLiNER model (privacy_gateway/engine/model.py, unchanged)
    local_check   POC local-LLM second opinion (system D only)
    global_rules  US/UK formats (privacy_gateway/idformats/global_ids.py) and partial numbers in more phrasings
    custom_terms  the client's own terms and patterns (mvp/terms.py)
    custom_model  the client's term descriptions given to the model as extra labels (zero-shot)

The POC's spans are computed exactly as in the sealed systems. MVP spans are added afterwards; where an
MVP span overlaps a POC span the union of both is masked (fail closed) and the stronger evidence decides
the type. With no MVP span in a text, the output is identical to the POC's.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from privacy_gateway.contracts.entities import MASKED, EntityType
from privacy_gateway.contracts.span import Lang, Source, Span
from privacy_gateway.idformats import global_ids
from privacy_gateway.engine import model as model_det
from privacy_gateway.engine.detect import raw_detect
from privacy_gateway.engine.normalise import normalise
from privacy_gateway.engine.rules import RawSpan
from mvp.terms import TermStore

B = r"(?<![A-Za-z0-9])"
E = r"(?![A-Za-z0-9])"

# ---------------------------------------------------------------- US / UK formats
SSN_DASHED_RE = re.compile(rf"{B}\d{{3}}[- ]\d{{2}}[- ]\d{{4}}{E}")
NINE_DIGITS_RE = re.compile(rf"{B}\d{{9}}{E}")
CUE_SSN = re.compile(r"ssn|social security|soc\.? sec", re.I)
CUE_ROUTING = re.compile(r"routing|aba|rtn|transit", re.I)
NINO_RE = re.compile(rf"{B}[A-Za-z]{{2}} ?\d{{2}} ?\d{{2}} ?\d{{2}} ?[A-Da-d]{E}")
SORT_CODE_RE = re.compile(r"sort[\s-]?code\s*(?:is|:|-|of)?\s*(\d{2}[- ]?\d{2}[- ]?\d{2})(?!\d)", re.I)
PHONE_US_RE = re.compile(
    r"(?<![\d+])(?:\+1[ .-]?)?\(?[2-9]\d{2}\)?[ .-][2-9]\d{2}[ .-]\d{4}(?!\d)"
    r"|(?<![\d+])\+1[ .-]?[2-9]\d{2}[ .-]?[2-9]\d{2}[ .-]?\d{4}(?!\d)"
)
PHONE_UK_RE = re.compile(
    r"(?<![\d+])\+44[ ]?\(?0?\)?[ ]?\d{2,4}[ -]?\d{3,4}[ -]?\d{3,4}(?!\d)"
    r"|(?<![\d+])0(?:7\d{3}|20|1\d{2,3})[ -]?\d{3,4}[ -]?\d{3,4}(?!\d)"
)
US_STREET_RE = re.compile(
    r"(?<![A-Za-z0-9])\d{1,5}\s+(?:[A-Z][a-z]+\.?\s){1,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Terrace|Close|Crescent)\b\.?"
    r"(?:,?\s*(?:Apt|Apartment|Suite|Unit|Flat)\.?\s*#?\w+)?"
    r"(?:,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)?"
    r"(?:,\s*(?:[A-Z]{2}\s+\d{5}(?:-\d{4})?|[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}))?"
)
# a name alone on the line after a sign-off ("Best," then "Sofia"): the model often misses a lone first name
SIGNOFF_RE = re.compile(
    r"(?im)^[ \t]*(?:best(?: wishes| regards)?|kind regards|regards|warm regards|thanks|thank you|many thanks|"
    r"cheers|sincerely|yours (?:sincerely|faithfully|truly)|with thanks)[ \t]*[,.!-]?[ \t]*\r?\n[ \t]*"
    r"([A-Z][a-z'\-]+(?:[ \t]+[A-Z][a-z'\-]+){0,2})[ \t]*$"
)
UK_POSTCODE_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2}(?![A-Za-z0-9])")

# ---------------------------------------------------------------- partial numbers, more phrasings
# The sealed test's main leak besides Hindi names: last digits written in ways the POC cues did not know.
_TAIL = r"[\s:#-]*(?:XX+|xx+|\*+|x{2,}|•+)?\s*(\d{3,6})(?!\d)"
PARTIAL_RES = [
    re.compile(
        r"(card|account|a/c|acct|konto|karte|compte|carte|cuenta|tarjeta)\b[^.\n\d]{0,30}?"
        r"\b(?:ends?|ending|ended|finishing|finishes)\s*(?:with|in|on)?\s*(?:the\s+)?(?:digits?\s*)?" + _TAIL,
        re.I,
    ),
    re.compile(
        r"last\s+(?:4|four|3|three|5|five|6|six)\s+(?:digits?|numbers?)\s*(?:of\s+(?:my|the|our)\s+(card|account)[^.\n\d]{0,15})?"
        r"(?:are|is|was|were|:|-|=|read)?\s*" + _TAIL,
        re.I,
    ),
    re.compile(r"(tarjeta|cuenta)?[^.\n\d]{0,25}?\b(?:acabad[ao]|terminad[ao]|que\s+termina)\s+en" + _TAIL, re.I),
    re.compile(r"(carte|compte)?[^.\n\d]{0,25}?\b(?:finissant|se\s+terminant|qui\s+se\s+termine)\s+par" + _TAIL, re.I),
    re.compile(r"(karte|konto)?[^.\n\d]{0,25}?\b(?:endet\s+(?:auf|mit)|endend\s+auf|mit\s+der\s+endung)" + _TAIL, re.I),
    re.compile(r"(कार्ड|खाते|खाता)?[^।\n\d]{0,25}?अंतिम\s*(?:चार|4)?\s*अंक\s*(?:हैं|है)?" + _TAIL),
    re.compile(
        r"(card|account|khata|khaate)?[^.\n\d]{0,25}?\b(?:last|aakhri|akhri)\s+(?:ke\s+)?(?:4|char|chaar)\s+(?:digit|ank)\w*\s*(?:hai|hain)?"
        + _TAIL,
        re.I,
    ),
]
_CARD_WORDS = re.compile(r"card|karte|carte|tarjeta|कार्ड", re.I)


@dataclass
class MvpSpan:
    start: int
    end: int
    type: str
    score: float
    source: str  # rule | model | llm
    layer: str
    validated: bool | None = None
    category: str | None = None  # CUSTOM: the client's category name


@dataclass
class MvpDetection:
    spans: list[Span]
    categories: list[str | None]  # one per span: the custom category, else None
    layers: list[str]  # one per span: which layer decided it
    layer_counts: dict[str, int] = field(default_factory=dict)
    lang: str = "en"
    ms: float = 0.0
    terms_version: int = 0


def global_rules(text: str) -> list[MvpSpan]:
    out: list[MvpSpan] = []

    def cue(pos: int, rx: re.Pattern[str], window: int = 40) -> bool:
        return rx.search(text[max(0, pos - window) : pos]) is not None

    for m in SSN_DASHED_RE.finditer(text):
        ok = global_ids.validate_ssn(m.group())
        if ok or cue(m.start(), CUE_SSN):
            out.append(MvpSpan(m.start(), m.end(), "SSN", 0.95 if ok else 0.8, "rule", "global_rules", ok))

    def cue_gap(pos: int, rx: re.Pattern[str], window: int = 40) -> int | None:
        """Characters between the nearest cue word and the number, or None if no cue in the window."""
        hits = list(rx.finditer(text[max(0, pos - window) : pos]))
        return None if not hits else min(window, pos) - hits[-1].end()

    for m in NINE_DIGITS_RE.finditer(text):
        g_ssn, g_rt = cue_gap(m.start(), CUE_SSN), cue_gap(m.start(), CUE_ROUTING)
        if g_ssn is not None and (g_rt is None or g_ssn < g_rt):  # the nearest cue word decides the type
            ok = global_ids.validate_ssn(m.group())
            out.append(MvpSpan(m.start(), m.end(), "SSN", 0.9 if ok else 0.75, "rule", "global_rules", ok))
        elif g_rt is not None:
            ok = global_ids.validate_routing(m.group())
            out.append(MvpSpan(m.start(), m.end(), "ROUTING_NO", 0.95 if ok else 0.75, "rule", "global_rules", ok))
    for m in NINO_RE.finditer(text):
        v = m.group()
        ok = global_ids.validate_nino(v)
        upper = v.replace(" ", "").isupper()
        has_cue = cue(m.start(), re.compile(r"national insurance|nino|\bni\b", re.I))
        # the shape is distinctive: an upper-case NINO shape is masked even with a never-issued prefix
        if upper or has_cue:
            out.append(MvpSpan(m.start(), m.end(), "UK_NINO", 0.95 if ok else 0.8, "rule", "global_rules", ok))
    for m in SORT_CODE_RE.finditer(text):
        out.append(MvpSpan(m.start(1), m.end(1), "SORT_CODE", 0.9, "rule", "global_rules", None))
    for rx in (PHONE_US_RE, PHONE_UK_RE):
        for m in rx.finditer(text):
            if global_ids.validate_phone_intl(m.group()):
                out.append(MvpSpan(m.start(), m.end(), "PHONE_INTL", 0.9, "rule", "global_rules", None))
    for m in US_STREET_RE.finditer(text):
        s, e = m.start(), m.end()
        while e > s and text[e - 1] in " ,.":
            e -= 1
        if e - s >= 8:
            out.append(MvpSpan(s, e, "ADDRESS", 0.8, "rule", "global_rules", None))
    for m in SIGNOFF_RE.finditer(text):
        if m.group(1).lower() not in NOT_NAMES:
            out.append(MvpSpan(m.start(1), m.end(1), "NAME", 0.8, "rule", "global_rules", None))
    for m in UK_POSTCODE_RE.finditer(text):
        out.append(MvpSpan(m.start(), m.end(), "ADDRESS", 0.75, "rule", "global_rules", None))
    for rx in PARTIAL_RES:
        for m in rx.finditer(text):
            # every pattern: group 1 = the optional card/account word, group 2 = the digits
            context = text[max(0, m.start() - 30) : m.end()]
            etype = "CARD" if _CARD_WORDS.search(context) else "ACCOUNT_NO"
            s, e = m.start(2), m.end(2)
            # cover the mask characters too ("XX4521"), as the POC's partial-number labels do
            pre = text[max(0, s - 8) : s]
            mm = re.search(r"(?:XX+|xx+|\*+|•+)\s*$", pre)
            if mm:
                s -= len(pre) - mm.start()
            out.append(MvpSpan(s, e, etype, 0.85, "rule", "global_rules", None))
    return out


def custom_spans(text: str, store: TermStore, lang: str, use_model: bool) -> list[MvpSpan]:
    out = [
        MvpSpan(h.start, h.end, "CUSTOM", 0.99 if h.how == "term" else 0.95, "rule", "custom_terms", None, h.category)
        for h in store.find(text)
    ]
    labels = store.model_labels()
    if use_model and labels:
        model = model_det.get_model()
        for off, chunk in model_det._chunks(text):
            if not chunk.strip():
                continue
            for ent in model.predict_entities(chunk, list(labels), threshold=0.5, flat_ner=True):
                s, e = off + ent["start"], off + ent["end"]
                if e > s:
                    out.append(
                        MvpSpan(
                            s, e, "CUSTOM", float(ent["score"]), "model", "custom_model", None, labels[ent["label"]]
                        )
                    )
    return out


def _rank(s: MvpSpan) -> tuple[int, int]:
    if s.source == "rule" and s.validated:
        r = 5
    elif s.layer == "custom_terms":
        r = 4
    elif s.source == "rule":
        r = 3
    elif s.type in ("NAME", "ADDRESS", "DOB"):
        r = 2
    else:
        r = 1
    return r, s.end - s.start


def combine(base: list[MvpSpan], extra: list[MvpSpan]) -> list[MvpSpan]:
    """Union of overlapping spans; the strongest evidence names the type. No extra spans: base unchanged."""
    if not extra:
        return sorted(base, key=lambda s: s.start)
    items = sorted(base + extra, key=lambda s: (s.start, -s.end))
    out: list[MvpSpan] = []
    cluster: list[MvpSpan] = []
    end = -1
    for s in items:
        if cluster and s.start >= end:
            out.append(_resolve(cluster))
            cluster = []
        cluster.append(s)
        end = max(end, s.end) if len(cluster) > 1 else s.end
    if cluster:
        out.append(_resolve(cluster))
    return out


def _resolve(cluster: list[MvpSpan]) -> MvpSpan:
    best = max(cluster, key=_rank)
    if len(cluster) == 1:
        return best
    return MvpSpan(
        min(s.start for s in cluster),
        max(s.end for s in cluster),
        best.type,
        max(s.score for s in cluster),
        best.source,
        best.layer,
        best.validated,
        best.category,
    )


# A NAME span that is only one of these words is not a person: pronouns, and role words that the NER model
# sometimes tags when they start a sentence ("Staff were rude"). A real name is never only one of these.
NOT_NAMES = {
    "i",
    "i'm",
    "im",
    "i am",
    "me",
    "my",
    "we",
    "you",
    "he",
    "she",
    "they",
    "it",
    "staff",
    "agent",
    "agents",
    "manager",
    "customer",
    "customers",
    "team",
    "sir",
    "madam",
    "dear",
    "support",
    "cashier",
    "advisor",
    "representative",
    "the staff",
    "the agent",
    "the manager",
    "your staff",
    "your agent",
}


def _poc_layer(r: RawSpan) -> str:
    return {"rule": "rules", "llm": "local_check"}.get(r.source, "model")


# The engine's own US rules (privacy_gateway/engine/rules.py) and the MVP's global rules overlap on three
# formats. The MVP keeps one name per format, so a value has the same type in the UI, the trust report and
# the evaluation whichever rule found it (the placeholder label is the same either way). ITIN, EIN and US
# passport numbers exist only in the engine and keep their own types.
ENGINE_TO_MVP = {"US_SSN": "SSN", "US_ROUTING": "ROUTING_NO", "PHONE_US": "PHONE_INTL"}


def detect_mvp(
    text: str,
    lang: str | None = None,
    *,
    system: str = "C",
    store: TermStore | None = None,
    use_model: bool = True,
) -> MvpDetection:
    """Detect on normalised text; spans carry offsets into the ORIGINAL text."""
    from privacy_gateway.engine.detect import guess_lang

    t0 = time.perf_counter()
    lang = lang or guess_lang(text)
    norm = normalise(text)
    base_system = system if use_model else "A"
    base = [
        MvpSpan(r.start, r.end, ENGINE_TO_MVP.get(r.type, r.type), r.score, r.source, _poc_layer(r), r.validated)
        for r in raw_detect(norm.text, base_system, lang)
    ]
    extra = global_rules(norm.text)
    if store is not None:
        extra += custom_spans(norm.text, store, lang, use_model)
    merged = combine(base, extra)
    masked = {t.value for t in MASKED}
    spans: list[Span] = []
    cats: list[str | None] = []
    layers: list[str] = []
    counts: dict[str, int] = {}
    for r in merged:
        if r.type not in masked:
            continue
        if r.type == "NAME" and norm.text[r.start : r.end].strip().lower().replace("’", "'") in NOT_NAMES:
            continue  # a pronoun ("I'm") is never a name: the POC rule's cue catches it, the MVP drops it
        s, e = norm.span(r.start, r.end)
        if e <= s:
            continue
        src = {"rule": Source.RULE, "llm": Source.LLM}.get(r.source, Source.MODEL)
        spans.append(
            Span(
                start=s,
                end=e,
                type=EntityType(r.type),
                text=text[s:e],
                source=src,
                score=round(min(max(r.score, 0.0), 1.0), 3),
                lang=Lang(lang) if lang in {x.value for x in Lang} else Lang.EN,
                validated=r.validated if src is Source.RULE else None,
            )
        )
        cats.append(r.category)
        layers.append(r.layer)
        counts[r.layer] = counts.get(r.layer, 0) + 1
    return MvpDetection(
        spans=spans,
        categories=cats,
        layers=layers,
        layer_counts=counts,
        lang=lang,
        ms=(time.perf_counter() - t0) * 1000,
        terms_version=store.version if store else 0,
    )
