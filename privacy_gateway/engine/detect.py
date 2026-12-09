"""The three compared systems and the span merger.

A  rules only
B  model only (GLiNER)
C  hybrid: rules for structured IDs, model for names/addresses/DOB, merged;
   model spans for IDs are kept where no rule fired (catches OCR-noisy IDs).
D  C, then the optional local checker looks at the uncertain detections.

Profiles. Every function here takes `profile`. "letters" (the default) is the evaluated behaviour and
is not changed by anything below. "chat" is opt-in, for short chat and agent prompts: it drops a few
model false alarms that only show up there ("you", "3 students", an "email" with no @) and stops a
rule address from swallowing a whole one-sentence message. docs/component/chat-profile.md has the detail.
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
PROFILES = ("letters", "chat")
# Chat profile: a rule address this many times longer than the model's address is a sentence, not an address.
CHAT_ADDRESS_MAX_RATIO = 2.5


def _check_profile(profile: str) -> str:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}: use one of {', '.join(PROFILES)}")
    return profile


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


def _chat_drop_wide_rule_addresses(spans: list[RawSpan]) -> list[RawSpan]:
    """Chat profile, hybrid only: drop a rule address that is really a whole sentence.

    The address rule reaches back from a postcode to the start of the sentence. In a letter that is the
    address line. In a one-sentence chat message it is the whole message, name, phone and IBAN included,
    and the merge below would then join everything into one ADDRESS placeholder. So when the model also
    found an address there, the rule span is dropped if it contains another detected span of a different
    type or is more than CHAT_ADDRESS_MAX_RATIO times as long as the model's address. The model span and
    every other span stay, so nothing that was detected becomes visible except the words between them.
    """
    model_addr = [s for s in spans if s.source == "model" and s.type == "ADDRESS"]
    if not model_addr:
        return spans
    out: list[RawSpan] = []
    for s in spans:
        if s.source == "rule" and s.type == "ADDRESS":
            over = [m for m in model_addr if s.start < m.end and m.start < s.end]
            if over:
                holds_other = any(
                    o.type != "ADDRESS" and s.start <= o.start and o.end <= s.end for o in spans if o is not s
                )
                too_long = any((s.end - s.start) > CHAT_ADDRESS_MAX_RATIO * (m.end - m.start) for m in over)
                if holds_other or too_long:
                    continue
        out.append(s)
    return out


def merge(spans: list[RawSpan], system: str, *, profile: str = "letters") -> list[RawSpan]:
    """Greedy: highest priority first, then longest; drop anything overlapping a kept span.

    In system C an overlapping lower-priority span is not just dropped, it extends the kept span (union):
    - context entities: a rule name overlapping a model name of the same type;
    - structured IDs: a model ID overlapping a rule ID. A rule often matches only part of an ID that is
      written with extra hyphens, a line break or look-alike letters; dropping the model's longer span
      left the rest of the ID visible (eval/robustness.py). The kept span keeps the rule's type.

    Under profile "chat" (system C only) over-wide rule addresses are dropped first; see
    _chat_drop_wide_rule_addresses. Profile "letters" takes the path above unchanged.
    """
    if _check_profile(profile) == "chat" and system == "C":
        spans = _chat_drop_wide_rule_addresses(spans)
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


# Chat profile: words the model tags as a person in prompts that name no one ("explain this to users").
CHAT_NOT_A_NAME = {
    "you",
    "user",
    "users",
    "team",
    "students",
    "people",
    "developer",
    "customer",
    "email",
    "address",
}
_NUMBER = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred)"
# "3 students", "ten developers": a count and one lower-case noun, never a person's name.
_CHAT_COUNT_NOUN = re.compile(rf"{_NUMBER}\s+[a-z]+")


def _is_chat_noise_name(text: str) -> bool:
    t = " ".join(text.split())
    words = t.lower().strip(".,!?:;").split()
    if words and words[0] in ("the", "a", "an", "my", "our", "your"):
        words = words[1:]
    if len(words) == 1 and words[0] in CHAT_NOT_A_NAME:
        return True
    return _CHAT_COUNT_NOUN.fullmatch(t.strip(".,!?:;")) is not None


def raw_detect(
    text: str,
    system: str,
    lang: str = "en",
    model_cache: list[RawSpan] | None = None,
    *,
    profile: str = "letters",
) -> list[RawSpan]:
    chat = _check_profile(profile) == "chat"
    if system == "D":  # C, then the local LLM checks the uncertain band (privacy_gateway/engine/escalate.py)
        from privacy_gateway.engine.escalate import escalate

        return escalate(text, raw_detect(text, "C", lang, model_cache, profile=profile))
    if system == "A":
        return merge(rules.detect(text, lang), "A", profile=profile)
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
        if chat:
            # An email or UPI handle always has an "@"; the rules find every one that does.
            if s.type in ("EMAIL", "UPI") and "@" not in frag:
                continue
            if s.type == "NAME" and _is_chat_noise_name(frag):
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
    return merge(rule_spans + model_spans, "C", profile=profile)


def _join_overlaps(mapped: list[tuple[int, int, RawSpan]], system: str) -> list[tuple[int, int, RawSpan]]:
    """Join spans that overlap once they are mapped back to the original text.

    Spans never overlap in the normalised text. They can in the original: one original character can
    become several normalised ones (a ligature, a fraction), and two neighbouring spans that split inside
    it both map back to that character. Overlapping spans cannot be replaced by placeholders, so they are
    joined: the range is the union and the type is that of the higher-priority span.
    """
    ordered = sorted(mapped, key=lambda x: (x[0], x[1]))
    if all(nxt[0] >= cur[1] for cur, nxt in zip(ordered, ordered[1:], strict=False)):
        return mapped  # the usual case: nothing overlaps, nothing changes (not even the order)
    rank_system = "C" if system == "D" else system
    out: list[tuple[int, int, RawSpan]] = []
    for s, e, r in ordered:
        if out and s < out[-1][1]:
            ps, pe, pr = out[-1]
            best = r if _priority(r, rank_system) > _priority(pr, rank_system) else pr
            out[-1] = (ps, max(pe, e), best)
            continue
        out.append((s, e, r))
    return out


def detect(text: str, system: str = "C", lang: str = "en", *, profile: str = "letters") -> tuple[list[Span], float]:
    """Detect on normalised text; return contract Spans with offsets into the ORIGINAL text, and ms taken.

    `profile` is "letters" (default, the evaluated behaviour) or "chat" (opt-in, see the module text).
    """
    _check_profile(profile)
    t0 = time.perf_counter()
    norm = normalise(text)
    raw = raw_detect(norm.text, system, lang, profile=profile)
    masked = {t.value for t in MASKED}
    mapped = [(*norm.span(r.start, r.end), r) for r in raw if r.type in masked]
    spans: list[Span] = []
    for s, e, r in _join_overlaps(mapped, system):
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


_CHAT_LANG_WORDS: dict[str, frozenset[str]] = {
    "de": frozenset(
        "ich und mit bitte meine mein sehr geehrte grüße nicht ist der das für eine einen wie kann danke "
        "heiße lautet wohne erreichen".split()
    ),
    "fr": frozenset(
        "je et mon ma madame monsieur merci cordialement le les est une bonjour vous des suis mes au "
        "appelle habite numéro joindre".split()
    ),
    "es": frozenset(
        "mi y por favor el cuenta estimado estimada atentamente gracias hola una para los llamo soy "
        "vivo número teléfono puede".split()
    ),
    "hi-Latn": frozenset(
        "mera meri hai hain ko ke ka ki karein kar nahi naam mujhe kya aap kripya karo dijiye".split()
    ),
}
_CHAT_EN_WORDS = frozenset(
    "the my and please dear regards is a an to of in for you with this that write about what how can "
    "i me it on are do does should would could will be have has not from at as or if when which who "
    "explain give make show tell find list fix help summarise summarize translate".split()
)
_LETTERS_ONLY = re.compile(r"[^\W\d_]+")


def guess_lang_chat(text: str) -> str:
    """Language guess for short chat and agent prompts (profile "chat").

    guess_lang matches fragments such as " y " or " hai", which is good enough for a full letter but
    calls an English one-liner Spanish or Hinglish on a single accidental hit; a Hinglish guess then holds
    the prompt for a missing name. Here whole words are matched, a language other than English needs at
    least two different words of its list and more of them than English has, so English wins ties.
    Devanagari script still means "hi".
    """
    if any("ऀ" <= c <= "ॿ" for c in text):
        return "hi"
    words = set(_LETTERS_ONLY.findall(text.lower()))
    english = len(words & _CHAT_EN_WORDS)
    best, best_hits = "en", 0
    for lang, vocab in _CHAT_LANG_WORDS.items():
        hits = len(words & vocab)
        if hits > best_hits:
            best, best_hits = lang, hits
    return best if best_hits >= 2 and best_hits > english else "en"
