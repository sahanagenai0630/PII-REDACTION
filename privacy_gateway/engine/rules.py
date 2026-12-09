"""System A: rules baseline — regex patterns + checksum validators + cue/word lists.

Structured IDs use a pattern and, where one exists, a checksum (Verhoeff, Luhn,
mod-97, ISO 7064, mod-23). A shape match whose checksum fails is still masked
when a cue word is nearby (fail closed, `validated=False`).
Names and addresses only have cue lists (salutations, "my name is", postcodes),
so they are expected to be the weak spot of this system.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

from privacy_gateway.idformats import eu, india, internal, us

B = r"(?<![A-Za-z0-9])"  # left boundary
E = r"(?![A-Za-z0-9])"  # right boundary
ND = r"(?<!\d)"
NDE = r"(?!\d)"


@dataclass
class RawSpan:
    start: int
    end: int
    type: str
    score: float
    source: str = "rule"
    validated: bool | None = None


def _cue_before(text: str, pos: int, cue_re: re.Pattern[str], window: int = 40) -> bool:
    return cue_re.search(text[max(0, pos - window) : pos]) is not None


def _rx(p: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(p, flags)


# ------------------------------------------------------------------ cue words
CUE_AADHAAR = _rx(r"aadhaa?r|आधार|uid", re.I)
CUE_NOT_ID = _rx(
    r"txn|transaction|utr|ref|réf|order|ticket|lenden|लेनदेन|संदर्भ|ऑर्डर|bestellung|rechnung|vorgang|commande|facture"
    r"|pedido|factura|transacci|opération|buchung",
    re.I,
)
CUE_CARD = _rx(r"card|karte|carte|tarjeta|कार्ड", re.I)
CUE_IBAN = _rx(r"iban|konto|compte|cuenta|account", re.I)
CUE_IFSC = _rx(r"ifsc", re.I)
CUE_TAXID = _rx(r"steuer|tax|identifikation", re.I)
CUE_NIR = _rx(r"sécurité sociale|securite sociale|nir|insee", re.I)
CUE_DNI = _rx(r"dni|nie|documento", re.I)
CUE_DOB = _rx(
    r"dob|d\.o\.b|date of birth|birth|born|जन्म|janam|geburtsdatum|geboren|naissance|née?\b|nacimiento|nacid[oa]",
    re.I,
)
CUE_PHONE = _rx(
    r"phone|mobile|tel|call|contact|telefon|téléphone|teléfono|joindre|llam|erreichen|फ़ोन|मोबाइल|संपर्क|number", re.I
)

CUE_SSN = _rx(r"ssn|social[ -]security|soc\.? ?sec", re.I)
CUE_ITIN = _rx(r"itin|taxpayer", re.I)
CUE_EIN = _rx(r"\bf?ein\b|employer id|tax id|\btin\b", re.I)
CUE_ROUTING = _rx(r"routing|\baba\b|\brtn\b", re.I)

MONTHS = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?"
    r"|nov(?:ember)?|dec(?:ember)?|januar|februar|märz|mai|juni|juli|oktober|dezember|janvier|février|mars|avril|juin"
    r"|juillet|août|septembre|octobre|novembre|décembre|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre"
    r"|octubre|noviembre|diciembre"
)
DATE_RE = _rx(
    rf"{ND}(?:\d{{1,2}}[./-]\d{{1,2}}[./-](?:19|20)\d{{2}}|\d{{1,2}}\.?\s(?:{MONTHS})\.?\s(?:19|20)\d{{2}}){NDE}", re.I
)

# ------------------------------------------------------------------ structured ID patterns
PAN_RE = _rx(rf"{B}[A-Za-z]{{5}}[0-9OolISB]{{4}}[A-Za-z]{E}")
# B, not just ND: digits glued to letters ("OD123456789012") are an order number, not an ID.
# Fail closed: such a run still trips the leftover scan, so the letter is held for a human.
AADHAAR_RE = _rx(rf"{B}[2-9]\d{{3}}(?:[ \t-]{{0,2}}|\n)\d{{4}}(?:[ \t-]{{0,2}}|\n)\d{{4}}{NDE}")
CARD_RE = _rx(rf"{B}(?:\d{{4}}[ -]?){{3}}\d{{4}}{NDE}|{B}\d{{13,19}}{NDE}")
IBAN_RE = _rx(rf"{B}[A-Z]{{2}}\d{{2}}(?:[ \n]?[A-Z0-9]{{4}}){{2,7}}(?:[ \n]?[A-Z0-9]{{1,4}})?")
IFSC_RE = _rx(rf"{B}[A-Z]{{4}}0[A-Z0-9]{{6}}{E}")
UPI_RE = _rx(rf"{B}[A-Za-z0-9._-]{{2,}}@[A-Za-z]{{2,}}(?![A-Za-z0-9@-]|\.[A-Za-z0-9])")
EMAIL_RE = _rx(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE_IN_RE = _rx(
    rf"{B}(?:(?:\+91|91|0)[ -]?)?[6-9]\d{{4}}[ -]?\d{{5}}{NDE}|{B}[6-9]\d{{2}}-\d{{3}}-\d{{4}}{NDE}|{B}\+91[ -]?[6-9]\d{{2}}[ -]\d{{3}}[ -]\d{{4}}{NDE}"
)
PHONE_EU_RE = _rx(
    rf"\+(?:49|33|34|31|39|32|43|351|353)[ \d]{{7,14}}\d{NDE}"  # international
    rf"|{ND}0(?:1[5-7]\d)[ /]?\d{{7,8}}{NDE}"  # DE mobile
    rf"|{ND}0[1-9](?:[ .]\d{{2}}){{4}}{NDE}"  # FR
    rf"|{ND}[67]\d{{2}} \d{{3}} \d{{3}}{NDE}"  # ES
)
DE_TAXID_RE = _rx(rf"{ND}\d{{2}} ?\d{{3}} ?\d{{3}} ?\d{{3}}{NDE}")
FR_NIR_RE = _rx(rf"{ND}[12] ?\d{{2}} ?(?:0[1-9]|1[0-2]) ?(?:\d{{2}}|2[AB]) ?\d{{3}} ?\d{{3}} ?\d{{2}}{NDE}")
ES_DNI_RE = _rx(rf"{B}[XYZ]?\d{{7,8}}[ -]?[A-Z]{E}")
# United States. Nine digits as 3-2-4 (SSN, ITIN); "dashed" means both hyphens are written.
US_SSN_RE = _rx(r"(?<![A-Za-z0-9])(?<![A-Za-z0-9]-)\d{3}([- ]?)\d{2}([- ]?)\d{4}(?![- ]?\d)")
US_EIN_RE = _rx(rf"{B}\d{{2}}-\d{{7}}{NDE}")
US_NINE_RE = _rx(rf"{B}\d{{9}}{NDE}")
PHONE_US_RE = _rx(
    rf"(?<![A-Za-z0-9+])(?:\+?1[ .-]?)?(?:\([2-9]\d{{2}}\)[ ]?|[2-9]\d{{2}}[ .-])[2-9]\d{{2}}[ .-]\d{{4}}{NDE}"
)
# In the four cue patterns below (passport, card tail, policy, claim) every run of whitespace has exactly
# one owner: an optional part takes the whitespace AFTER it, never the whitespace before. Written the
# other way round (\s*(?:no)?\s*(?:is)?\s*[:#]?\s*) the same spaces could be shared out between four \s*
# in every possible way, and "passport" followed by a few hundred spaces took seconds to reject. The
# matches are the same; tests/unit/test_rules_equivalence.py compares old and new on the dev and train
# letters and on generated strings, and tests/unit/test_rules_timing.py times them.
US_PASSPORT_CUE_RE = _rx(
    r"(?i:passport)\s*(?:(?i:no\.?|number|num|#)\s*)?(?:(?i:is)\s*)?(?:[:#]\s*)?([A-Za-z]\d{8}|\d{9})(?![A-Za-z0-9])"
)
POLICY_RES = [re.compile(B + p.pattern + E) for p in internal.POLICY_PATTERNS]
CLAIM_RES = [re.compile(B + p.pattern + E) for p in internal.CLAIM_PATTERNS]

ACCT_CUE_RE = _rx(
    r"(?:account|a/c|acct|konto|kontos|compte|cuenta|खाता|khata)"
    r"(?:\s*(?:no\.?|number|num|nr\.?|n°|संख्या))?"
    r"(?:\s*(?:ending(?:\s+in)?|mit\s+der\s+endung|se\s+terminant\s+par|terminada\s+en|ending))?"
    r"[\s:.#()-]{0,4}((?:XX+|xx+|\*+)?\d{4,18})(?!\d)",
    re.I,
)
CARD_TAIL_RE = _rx(
    r"(?:card|karte|carte|tarjeta|कार्ड)\s*(?:no\.?\s*)?(?:ending(?:\s+in)?|mit\s+(?:der\s+)?endung|se\s+terminant\s+par|terminada\s+en|xx+|\*+)\s*(\d{4})(?!\d)",
    re.I,
)
POLICY_CUE_RE = _rx(
    r"(?i:policy|police|polizze|versicherungsnummer|póliza|poliza|contrat|पॉलिसी)\s*(?:(?i:no\.?|number|nr\.?|n°|n\.º|संख्या)\s*)?(?:[:#]\s*)?([A-Z][A-Z0-9/-]{5,}\d)"
)
CLAIM_CUE_RE = _rx(
    r"(?i:claim|schaden(?:nummer)?|sinistre|siniestro|dossier|दावा)\s*(?:(?i:no\.?|number|nr\.?|n°|संख्या|reference|lautet|est|es)\s*)?(?:[:#]\s*)?([A-Z]{2,3}[A-Z0-9-]{4,}\d)"
)

# ------------------------------------------------------------------ names
_CAP = r"(?:[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’]+(?:-[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’]+)?|[A-Z]\.)"
_NAME_SEQ = rf"({_CAP}(?:[ ]{_CAP}){{0,3}})"
_DEV = r"[ऀ-ॿ]+"
HONORIFIC = r"(?:Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Shri|Smt\.?|Sri|Herr|Frau|M\.|Mme|Sr\.|Sra\.|D\.)"

NAME_CUES = [
    r"(?i:my name is|i am|i,|this is|dear|mera naam|main|from:|bin|soy|nominee is|wife|husband|son|daughter|father|mother|joint holder|patni|bete|papa)",
    r"(?i:mein name ist|hier schreibt|ich,|von:|frau|sohn|bezugsberechtigt ist)",
    r"(?i:je m'appelle|je soussignée?\(?e?\)?|de :|épouse|fils|bénéficiaire est)",
    r"(?i:me llamo|yo,|les escribe|de:|esposa|hijo|cotitular es)",
]
# Cue part is case-insensitive; the name part must be Capitalised (scoped (?i:...) flag).
NAME_CUE_RES = [re.compile(rf"{c}[ \t]+(?:{HONORIFIC}[ ])?{_NAME_SEQ}") for c in NAME_CUES]
NAME_CUE_RES += [
    re.compile(rf"^{_NAME_SEQ}\s(?:ici|here|hier)\b", re.M),
    re.compile(rf"{HONORIFIC}\s{_NAME_SEQ}"),
]
NAME_DEV_RES = [
    re.compile(rf"मेरा नाम\s+(?:श्री\s|श्रीमती\s|डॉ\.\s)?({_DEV}(?:\s{_DEV}){{0,2}}?)\s+है"),
    re.compile(rf"मैं\s+(?:श्री\s|श्रीमती\s|डॉ\.\s)?({_DEV}\s{_DEV}|{_CAP}\s{_CAP}),"),
    re.compile(rf"(?:श्री|श्रीमती|डॉ\.|पत्नी|पिता)\s+({_DEV}\s{_DEV})"),
    re.compile(rf"प्रेषक:\s+({_DEV}\s{_DEV})"),
]
CLOSING_RE = re.compile(
    r"^(?:regards|thanks and regards|thanks|yours faithfully|sincerely|mit freundlichen grüßen|viele grüße|cordialement|bien à vous|atentamente|saludos|un saludo|dhanyavaad|धन्यवाद|भवदीय|सादर),?\s*$",
    re.I | re.M,
)
NOT_NAMES = {
    "sir",
    "madam",
    "team",
    "customer",
    "care",
    "branch",
    "manager",
    "the",
    "bank",
    "service",
    "kunde",
    "client",
}

# ------------------------------------------------------------------ addresses
PIN_RE = re.compile(r"(?<!\d)[1-8]\d{5}(?!\d)")
POSTCODE_RE = re.compile(r"(?<!\d)\d{5}\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]+(?:[ -][A-ZÀ-Ý][\wÀ-ÿ'’-]+)?")
ADDRESS_CUE_RE = re.compile(
    r"(?:address(?: is| to)?|new address is|live at|residing at|adresse(?: in| pour)?|anschrift|dirección(?: a)?|पता बदलकर|address change karke)\s+",
    re.I,
)
STREET_RE = re.compile(
    r"\d+\s?,?\s?[A-ZÀ-Ý]|(?:straße|str\.|weg|gasse|platz|allee|ring|rue|avenue|boulevard|chemin|impasse|allée|place|quai|calle|"
    r"avenida|paseo|pasaje|plaza|camino|ronda|vía|travesía|callejón|c\.|marg|road|nagar|lane|colony|मार्ग|नगर|कॉलोनी|मकान)",
    re.I,
)


# The character classes of EMAIL_RE and UPI_RE, for the linear scans below.
_EMAIL_LOCAL = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.!#$%&'*+/=?^_`{|}~-")
_EMAIL_DOMAIN_RE = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_UPI_LOCAL = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")
_UPI_HANDLE_RE = re.compile(r"[A-Za-z]{2,}(?![A-Za-z0-9@-]|\.[A-Za-z0-9])")
_ASCII_ALNUM = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")


def iter_emails(text: str) -> Iterator[tuple[int, int]]:
    """(start, end) of every match EMAIL_RE.finditer(text) would give, in one pass over the text.

    EMAIL_RE alone re-reads a long run of letters with no usable "@" once for every start position
    (20,000 letters: seconds). Here the "@" signs are visited in order: the local part is the run of
    allowed characters right before the "@" (no further left than the end of the previous match, as
    finditer does), and the domain is matched once after it. An "@" whose domain does not match cannot be
    part of any match, because the local part cannot contain "@".
    """
    pos = 0
    at = text.find("@")
    while at >= 0:
        start = at
        while start > pos and text[start - 1] in _EMAIL_LOCAL:
            start -= 1
        m = _EMAIL_DOMAIN_RE.match(text, at + 1) if start < at else None
        if m:
            yield start, m.end()
            pos = m.end()
        at = text.find("@", max(at + 1, pos))


def iter_upis(text: str) -> Iterator[tuple[int, int]]:
    """(start, end) of every match UPI_RE.finditer(text) would give, in one pass over the text.

    Same idea as iter_emails. The match starts at the first place in the run before the "@" that is not
    glued to a letter or digit on its left (UPI_RE's left boundary) and still leaves two characters
    before the "@".
    """
    pos = 0
    at = text.find("@")
    while at >= 0:
        run = at
        while run > pos and text[run - 1] in _UPI_LOCAL:
            run -= 1
        start = run
        while start <= at - 2 and start > 0 and text[start - 1] in _ASCII_ALNUM:
            start += 1
        m = _UPI_HANDLE_RE.match(text, at + 1) if start <= at - 2 else None
        if m:
            yield start, m.end()
            pos = m.end()
        at = text.find("@", max(at + 1, pos))


def inside_or_around(spans: list[tuple[int, int]], starts: list[int], start: int, end: int) -> bool:
    """True when [start, end) lies inside one of `spans` or contains one.

    `spans` must be in text order and not overlap (what finditer gives), and `starts` their first
    elements. Two binary searches instead of a walk over every span for every candidate number.
    """
    i = bisect_right(starts, start) - 1  # the last span starting at or before `start`
    if i >= 0 and end <= spans[i][1]:
        return True
    j = bisect_left(starts, start)  # the first span starting at or after `start`: it ends earliest
    return j < len(spans) and spans[j][1] <= end


def third_line_after(text: str, pos: int) -> tuple[int, str] | None:
    """(offset, line) of the third line counted from `pos` (the rest of the line at `pos` is the first).

    None when fewer than two line breaks follow. Three finds: the earlier code split the whole rest of
    the text once per closing word.
    """
    first_nl = text.find("\n", pos)
    second_nl = text.find("\n", first_nl + 1) if first_nl >= 0 else -1
    if second_nl < 0:
        return None
    off = second_nl + 1
    third_nl = text.find("\n", off)
    return off, text[off : len(text) if third_nl < 0 else third_nl]


SENTENCE_END_RE = re.compile(r"\.(?:\s|$)|\n| kar dijiye| कर दें")


def cue_sentence_ends(text: str) -> list[tuple[int, int]]:
    """For every address cue: (where the cue ends, where its sentence ends).

    The sentence end is the first full stop, line break or closing phrase after the cue, or 100
    characters on when there is none. It is searched once and reused while it still lies ahead: the
    first end at or after an earlier position is also the first one at or after any later position
    before it. Searching the rest of the text again for every cue word was quadratic in a text with many
    cues and no full stop.
    """
    out: list[tuple[int, int]] = []
    end_m: re.Match[str] | None = None
    searched = False
    for cm in ADDRESS_CUE_RE.finditer(text):
        if not searched or (end_m is not None and end_m.start() < cm.end()):
            end_m = SENTENCE_END_RE.search(text, cm.end())
            searched = True
        out.append((cm.end(), end_m.start() if end_m else cm.end() + min(100, len(text) - cm.end())))
    return out


def _strip_span(text: str, s: int, e: int) -> tuple[int, int]:
    while s < e and text[s] in " ,.;:\n\t-":
        s += 1
    while e > s and text[e - 1] in " ,.;:\n\t-":
        e -= 1
    return s, e


def detect_names(text: str) -> list[RawSpan]:
    out: list[RawSpan] = []
    for rx in NAME_CUE_RES:
        for m in rx.finditer(text):
            s, e = m.span(1)
            words = text[s:e].split()
            while words and words[-1].lower().strip(".,") in NOT_NAMES | {"and", "und", "et", "y"}:
                words.pop()
            if not words or words[0].lower().strip(".,") in NOT_NAMES:
                continue
            if len(words) == 1 and len(words[0]) < 3:
                continue
            e = s + len(" ".join(words))
            if text[s:e] != " ".join(words):  # multi-space inside: keep original end
                e = m.end(1)
            out.append(RawSpan(s, e, "NAME", 0.6))
    for rx in NAME_DEV_RES:
        for m in rx.finditer(text):
            out.append(RawSpan(m.start(1), m.end(1), "NAME", 0.6))
    # signature: the line right after a closing word
    for m in CLOSING_RE.finditer(text):
        nl = text.find("\n", m.end())
        if nl < 0:
            continue
        line_end = text.find("\n", nl + 1)
        line_end = len(text) if line_end < 0 else line_end
        line = text[nl + 1 : line_end]
        hm = re.match(rf"(?:{HONORIFIC}\s|श्री\s|श्रीमती\s|डॉ\.\s)?", line)
        off = hm.end() if hm else 0
        cand = line[off:].strip()
        if cand and len(cand.split()) <= 4 and not re.search(r"\d|@", cand):
            s = nl + 1 + off
            out.append(RawSpan(s, s + len(cand), "NAME", 0.65))
    return out


def detect_addresses(text: str) -> list[RawSpan]:
    out: list[RawSpan] = []
    anchors = [(m.start(), m.end()) for m in PIN_RE.finditer(text)]
    anchors += [(m.start(), m.end()) for m in POSTCODE_RE.finditer(text)]
    for a_start, a_end in anchors:
        left_limit = max(0, a_start - 120)
        seg = text[left_limit:a_start]
        cut = max(seg.rfind("\n"), seg.rfind(". "), seg.rfind("? "))
        start = left_limit + (cut + 1 if cut >= 0 else 0)
        for cm in ADDRESS_CUE_RE.finditer(text, start, a_start):
            start = cm.end()
        s, e = _strip_span(text, start, a_end)
        if s < e and STREET_RE.search(text[s:e]):
            out.append(RawSpan(s, e, "ADDRESS", 0.7))
    # signature block: a street-like line right after the signature name
    for m in CLOSING_RE.finditer(text):
        third = third_line_after(text, m.end())
        if third is not None:
            off, cand = third
            if (
                cand.strip()
                and "@" not in cand
                and STREET_RE.search(cand)
                and len(cand) < 120
                and not DATE_RE.search(cand)
                and not cand.rstrip().endswith(":")
            ):
                s, e = _strip_span(text, off, off + len(cand))
                out.append(RawSpan(s, e, "ADDRESS", 0.6))
    # cue without postcode: "my new address is X." (to sentence end)
    for cue_end, e in cue_sentence_ends(text):
        s, e = _strip_span(text, cue_end, e)
        if s < e and STREET_RE.search(text[s:e]) and e - s < 140:
            out.append(RawSpan(s, e, "ADDRESS", 0.6))
    return out


def detect_dob(text: str) -> list[RawSpan]:
    return [
        RawSpan(m.start(), m.end(), "DOB", 0.85)
        for m in DATE_RE.finditer(text)
        if _cue_before(text, m.start(), CUE_DOB, 45)
    ]


def detect_ids(text: str, lang: str | None = None) -> list[RawSpan]:
    out: list[RawSpan] = []
    add = out.append
    # Digits right after an account cue ("account number 9845012763", "a/c no. ...") are an account
    # number even in the shape of a mobile, Aadhaar or card number: we follow the customer's words.
    # The ACCOUNT_NO span then covers the WHOLE matched number, so "98450 12763" never leaves half
    # unmasked (the cue pattern alone only captures the first block of digits).
    acct_digits = [m.span(1) for m in ACCT_CUE_RE.finditer(text)]
    acct_starts = [a for a, _ in acct_digits]

    def after_account_cue(start: int, end: int) -> bool:
        return inside_or_around(acct_digits, acct_starts, start, end)

    for s, e in iter_emails(text):
        add(RawSpan(s, e, "EMAIL", 0.99, validated=india.validate_email(text[s:e])))
    for s, e in iter_upis(text):
        ok = india.validate_upi(text[s:e])
        if ok or re.search(r"upi", text[max(0, s - 30) : s], re.I):
            add(RawSpan(s, e, "UPI", 0.97 if ok else 0.8, validated=ok))
    for m in PAN_RE.finditer(text):
        v = m.group()
        digits = sum(c.isdigit() for c in v[5:9])
        if digits < 2:
            continue
        strict = india.validate_pan(v)
        add(RawSpan(m.start(), m.end(), "PAN", 0.98 if strict else 0.85, validated=strict))
    for m in AADHAAR_RE.finditer(text):
        if after_account_cue(*m.span()):
            add(RawSpan(m.start(), m.end(), "ACCOUNT_NO", 0.85))
            continue
        ok = india.validate_aadhaar(re.sub(r"\s", "", m.group()))
        cue = _cue_before(text, m.start(), CUE_AADHAAR)
        if ok and not cue and _cue_before(text, m.start(), CUE_NOT_ID, 25):
            continue  # Verhoeff passes by chance for 1 in 10 numbers: a reference number, not an Aadhaar
        if ok or cue:
            add(RawSpan(m.start(), m.end(), "AADHAAR", 0.97 if ok else 0.8, validated=ok))
    for m in CARD_RE.finditer(text):
        if after_account_cue(*m.span()):
            add(RawSpan(m.start(), m.end(), "ACCOUNT_NO", 0.85))
            continue
        ok = india.validate_card(m.group())
        if ok or _cue_before(text, m.start(), CUE_CARD, 30):
            add(RawSpan(m.start(), m.end(), "CARD", 0.97 if ok else 0.75, validated=ok))
    for m in CARD_TAIL_RE.finditer(text):
        add(RawSpan(m.start(1), m.end(1), "CARD", 0.9, validated=None))
    for m in IBAN_RE.finditer(text):
        cand = m.group()
        found = False
        for end in range(len(cand), 14, -1):
            if cand[end - 1] in " \n":
                continue
            if eu.validate_iban(cand[:end]):
                add(RawSpan(m.start(), m.start() + end, "IBAN", 0.99, validated=True))
                found = True
                break
        if not found and _cue_before(text, m.start(), CUE_IBAN, 25):
            add(RawSpan(m.start(), m.end(), "IBAN", 0.75, validated=False))
    for m in IFSC_RE.finditer(text):
        ok = india.validate_ifsc(m.group())
        if ok or _cue_before(text, m.start(), CUE_IFSC, 20):
            add(RawSpan(m.start(), m.end(), "IFSC", 0.97 if ok else 0.8, validated=ok))
    for m in PHONE_IN_RE.finditer(text):
        if after_account_cue(*m.span()):
            add(RawSpan(m.start(), m.end(), "ACCOUNT_NO", 0.85))  # the whole number, every digit
            continue
        add(RawSpan(m.start(), m.end(), "PHONE_IN", 0.9, validated=india.validate_phone_in(m.group())))
    for m in PHONE_EU_RE.finditer(text):
        add(RawSpan(m.start(), m.end(), "PHONE_EU", 0.9))
    for m in DE_TAXID_RE.finditer(text):
        # 11 digits pass ISO 7064 by chance ~1 in 10: outside German letters require a cue
        # Masking needs only the ISO 7064 check digit; `validated` also needs the official digit-repetition
        # rule, so an IdNr that breaks only that rule is still masked, as shape-only (fail closed).
        idnr = re.sub(r"\D", "", m.group())
        check_ok = eu.de_taxid_check_digit(idnr[:10]) == idnr[10]
        ok = eu.validate_de_taxid(idnr)
        cue = _cue_before(text, m.start(), CUE_TAXID)
        if (check_ok and (lang in (None, "de") or cue)) or cue:
            add(RawSpan(m.start(), m.end(), "DE_TAXID", 0.95 if ok else 0.75, validated=ok))
    for m in FR_NIR_RE.finditer(text):
        ok = eu.validate_fr_nir(m.group())
        if ok or _cue_before(text, m.start(), CUE_NIR):
            add(RawSpan(m.start(), m.end(), "FR_NIR", 0.97 if ok else 0.75, validated=ok))
    for m in ES_DNI_RE.finditer(text):
        ok = eu.validate_es_dni(m.group())
        if ok or _cue_before(text, m.start(), CUE_DNI):
            add(RawSpan(m.start(), m.end(), "ES_DNI", 0.97 if ok else 0.75, validated=ok))
    out.extend(s for s in detect_us_ids(text) if not after_account_cue(s.start, s.end))
    for rx in POLICY_RES:
        for m in rx.finditer(text):
            add(RawSpan(m.start(), m.end(), "POLICY_NO", 0.95, validated=True))
    for m in POLICY_CUE_RE.finditer(text):
        add(RawSpan(m.start(1), m.end(1), "POLICY_NO", 0.8))
    for rx in CLAIM_RES:
        for m in rx.finditer(text):
            add(RawSpan(m.start(), m.end(), "CLAIM_NO", 0.95, validated=True))
    for m in CLAIM_CUE_RE.finditer(text):
        add(RawSpan(m.start(1), m.end(1), "CLAIM_NO", 0.8))
    for m in ACCT_CUE_RE.finditer(text):
        add(RawSpan(m.start(1), m.end(1), "ACCOUNT_NO", 0.85))
    return out


def detect_us_ids(text: str) -> list[RawSpan]:
    """United States identifiers (privacy_gateway/idformats/us.py). Not part of the scored evaluation.

    A number written 123-45-6789 is masked as an SSN on its shape alone when it is in an issued range.
    Without the hyphens, nine digits are too common (order and reference numbers), so a cue word is
    needed; the leftover scan still holds a letter with an unexplained nine-digit run for a person.
    """
    out: list[RawSpan] = []
    add = out.append
    for m in US_SSN_RE.finditer(text):
        dashed = m.group(1) == "-" and m.group(2) == "-"
        ssn_cue = _cue_before(text, m.start(), CUE_SSN)
        itin_cue = _cue_before(text, m.start(), CUE_ITIN)
        if us.validate_itin(m.group()) and (dashed or itin_cue or ssn_cue):
            add(RawSpan(m.start(), m.end(), "US_ITIN", 0.97, validated=True))
        elif itin_cue and not ssn_cue:
            add(RawSpan(m.start(), m.end(), "US_ITIN", 0.75, validated=False))
        elif us.validate_ssn(m.group()) and (dashed or ssn_cue):
            add(RawSpan(m.start(), m.end(), "US_SSN", 0.97 if dashed else 0.9, validated=True))
        elif ssn_cue:  # never-issued range or mistyped, but the customer called it an SSN (fail closed)
            add(RawSpan(m.start(), m.end(), "US_SSN", 0.75, validated=False))
    for m in US_EIN_RE.finditer(text):
        if _cue_before(text, m.start(), CUE_EIN):
            add(RawSpan(m.start(), m.end(), "US_EIN", 0.85))
    for m in US_NINE_RE.finditer(text):
        if _cue_before(text, m.start(), CUE_ROUTING, 30):
            ok = us.validate_routing(m.group())
            add(RawSpan(m.start(), m.end(), "US_ROUTING", 0.95 if ok else 0.75, validated=ok))
    for m in PHONE_US_RE.finditer(text):
        add(RawSpan(m.start(), m.end(), "PHONE_US", 0.9, validated=us.validate_phone_us(m.group())))
    for m in US_PASSPORT_CUE_RE.finditer(text):
        add(RawSpan(m.start(1), m.end(1), "US_PASSPORT", 0.85))
    return out


def detect(text: str, lang: str | None = None) -> list[RawSpan]:
    """All rule spans (may overlap; the merger resolves them)."""
    return detect_ids(text, lang) + detect_dob(text) + detect_names(text) + detect_addresses(text)
