"""The faster rule patterns and scans find exactly what the earlier ones found.

Four cue patterns (passport, card tail, policy, claim) were rewritten because a cue word followed by a
long run of spaces took seconds to reject, and a few scans were rewritten because they re-read the same
text once per start position. POLICY and CLAIM are part of the evaluated detector, so "the same matches"
is proven here, not assumed: each old pattern is kept below word for word and compared with the new one
on every dev and train letter (never the sealed test split) and on generated strings.

Everything here is synthetic. No model is loaded.
"""

from __future__ import annotations

import itertools
import json
import random
import re
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

from privacy_gateway.engine import hold, rules

ROOT = Path(__file__).resolve().parents[2]
SPLITS = ROOT / "data" / "splits"

# ------------------------------------------------------------------ the earlier patterns, word for word
OLD_US_PASSPORT_CUE_RE = re.compile(
    r"(?i:passport)\s*(?i:no\.?|number|num|#)?\s*(?i:is)?\s*[:#]?\s*([A-Za-z]\d{8}|\d{9})(?![A-Za-z0-9])"
)
OLD_CARD_TAIL_RE = re.compile(
    r"(?:card|karte|carte|tarjeta|कार्ड)\s*(?:no\.?)?\s*(?:ending(?:\s+in)?|mit\s+(?:der\s+)?endung|se\s+terminant\s+par|terminada\s+en|xx+|\*+)\s*(\d{4})(?!\d)",
    re.I,
)
OLD_POLICY_CUE_RE = re.compile(
    r"(?i:policy|police|polizze|versicherungsnummer|póliza|poliza|contrat|पॉलिसी)\s*(?i:no\.?|number|nr\.?|n°|n\.º|संख्या)?\s*[:#]?\s*([A-Z][A-Z0-9/-]{5,}\d)"
)
OLD_CLAIM_CUE_RE = re.compile(
    r"(?i:claim|schaden(?:nummer)?|sinistre|siniestro|dossier|दावा)\s*(?i:no\.?|number|nr\.?|n°|संख्या|reference|lautet|est|es)?\s*[:#]?\s*([A-Z]{2,3}[A-Z0-9-]{4,}\d)"
)
OLD_EMAIL_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
OLD_UPI_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}(?![A-Za-z0-9@-]|\.[A-Za-z0-9])")
OLD_EMAIL_LIKE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*")

CUE_PAIRS = {
    "passport": (OLD_US_PASSPORT_CUE_RE, rules.US_PASSPORT_CUE_RE),
    "card_tail": (OLD_CARD_TAIL_RE, rules.CARD_TAIL_RE),
    "policy": (OLD_POLICY_CUE_RE, rules.POLICY_CUE_RE),
    "claim": (OLD_CLAIM_CUE_RE, rules.CLAIM_CUE_RE),
}


def _old_inside_or_around(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(a <= start and end <= b or (start <= a and b <= end) for a, b in spans)


def _old_third_line_after(text: str, pos: int) -> tuple[int, str] | None:
    lines = text[pos:].split("\n")
    if len(lines) >= 3:
        return pos + len(lines[0]) + 1 + len(lines[1]) + 1, lines[2]
    return None


# ------------------------------------------------------------------ inputs
def _letters(split: str) -> list[str]:
    assert split in ("dev", "train")  # the test split stays sealed
    path = SPLITS / f"{split}.jsonl"
    if not path.is_file():
        pytest.skip(f"{path.name} is not in this checkout")
    with path.open(encoding="utf-8") as f:
        return [json.loads(line)["text"] for line in f if line.strip()]


def _signature(rx: re.Pattern[str], text: str) -> list[tuple[tuple[int, int], tuple[tuple[int, int], ...]]]:
    """Every match of rx in text: its span and the span of each group."""
    return [(m.span(), tuple(m.span(i) for i in range(1, (rx.groups or 0) + 1))) for m in rx.finditer(text)]


CUES = {
    "passport": ["passport", "Passport", "PASSPORT", "my passport", "passportpassport"],
    "card_tail": ["card", "Card", "karte", "carte", "tarjeta", "कार्ड", "credit card"],
    "policy": ["policy", "Policy", "POLICY", "police", "polizze", "versicherungsnummer", "póliza", "contrat", "पॉलिसी"],
    "claim": ["claim", "Claim", "CLAIM", "schaden", "schadennummer", "sinistre", "siniestro", "dossier", "दावा"],
}
NUMBER_WORDS = {
    "passport": ["", "no", "no.", "No.", "number", "num", "#", "is", "no is", "number is", "NUMBER IS", "# is"],
    "card_tail": [
        "",
        "no",
        "no.",
        "ending",
        "ending in",
        "no. ending in",
        "mit endung",
        "mit der endung",
        "se terminant par",
        "terminada en",
        "xx",
        "XXXX",
        "***",
        "no xx",
        "ending  in",
    ],
    "policy": ["", "no", "no.", "No", "NO", "number", "NUMBER", "nr", "nr.", "NR.", "n°", "n.º", "संख्या", "num"],
    "claim": ["", "no", "no.", "NO", "number", "nr.", "n°", "संख्या", "reference", "lautet", "est", "es", "ES", "EST"],
}
PUNCT = ["", ":", "#", ":#", "-", "."]
IDS = {
    "passport": [
        "A12345678",
        "123456789",
        "a12345678",
        "A1234567",
        "1234567890",
        "AB1234567",
        "A12345678X",
        "12345678",
    ],
    "card_tail": ["4521", "452", "45213", "0000", "x4521", "4521.", "45 21"],
    "policy": [
        "POL-IN-2024-0081234",
        "HLT/2023/004512",
        "VS-48213377-DE",
        "NUMBER123456",
        "NO-12345",
        "NR99999",
        "ABCDE1",
        "ABCD1",
        "pol-in-2024-0081234",
        "P123456",
        "PX/77-881",
        "1234567",
    ],
    "claim": [
        "CLM-2025-004817",
        "CL2509001234",
        "ESTA12345",
        "ES123456",
        "NO-123456",
        "REFERENCE77",
        "AB12",
        "clm-2025-004817",
        "CLMX-1",
        "ABC-99-7",
        "1234567",
    ],
}


def _separator(rng: random.Random) -> str:
    """Whitespace up to 12 wide: mostly spaces, sometimes a tab, a line break or a no-break space."""
    width = rng.choice([0, 0, 1, 1, 1, 2, 3, 5, 8, 12])
    return "".join(rng.choice("     \t\n ") for _ in range(width))


def _generated(kind: str, n: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    out: list[str] = []
    for _ in range(n):
        parts = [
            rng.choice(["", "My ", "re: ", "x"]),
            rng.choice(CUES[kind]),
            _separator(rng),
            rng.choice(NUMBER_WORDS[kind]),
            _separator(rng),
            rng.choice(PUNCT if kind != "card_tail" or rng.random() < 0.3 else [""]),
            _separator(rng),
            rng.choice(IDS[kind]),
            rng.choice(["", ".", " today", "9", "X", "\n"]),
        ]
        if rng.random() < 0.15:  # two cues in one string, the second right after the first
            parts += [" ", rng.choice(CUES[kind]), _separator(rng), rng.choice(IDS[kind])]
        out.append("".join(parts))
    return out


GENERATED_PER_PATTERN = 6000


# ------------------------------------------------------------------ the four cue patterns
@pytest.mark.parametrize("kind", sorted(CUE_PAIRS))
def test_cue_pattern_is_unchanged_on_generated_strings(kind: str) -> None:
    old, new = CUE_PAIRS[kind]
    strings = _generated(kind, GENERATED_PER_PATTERN, seed=20261207)
    assert len(set(strings)) >= 5000
    matched = 0
    for text in strings:
        want = _signature(old, text)
        assert _signature(new, text) == want, repr(text)
        matched += bool(want)
    # the comparison means something only if both outcomes are well represented
    assert matched > 500 and len(strings) - matched > 500


@pytest.mark.parametrize("kind", sorted(CUE_PAIRS))
def test_cue_pattern_is_unchanged_on_every_combination_of_its_parts(kind: str) -> None:
    old, new = CUE_PAIRS[kind]
    seps = ["", " ", "  ", "\n", " \t "]
    for cue, word, punct, ident in itertools.product(CUES[kind], NUMBER_WORDS[kind], PUNCT, IDS[kind]):
        for a, b in itertools.product(seps, repeat=2):
            text = f"{cue}{a}{word}{b}{punct}{a}{ident}"
            assert _signature(new, text) == _signature(old, text), repr(text)


@pytest.mark.parametrize("split", ["dev", "train"])
def test_cue_patterns_are_unchanged_on_the_letters(split: str) -> None:
    letters = _letters(split)
    hits = dict.fromkeys(CUE_PAIRS, 0)
    for text in letters:
        for kind, (old, new) in CUE_PAIRS.items():
            want = _signature(old, text)
            assert _signature(new, text) == want, kind
            hits[kind] += len(want)
    assert hits["policy"] > 0 and hits["claim"] > 0  # the evaluated rules do fire on these letters


# ------------------------------------------------------------------ email and UPI scans
def _fuzz(alphabet: str, n: int, max_len: int, seed: int) -> Iterable[str]:
    rng = random.Random(seed)
    for _ in range(n):
        yield "".join(rng.choice(alphabet) for _ in range(rng.randint(0, max_len)))


SCANS: dict[str, tuple[re.Pattern[str], Callable[[str], Iterable[tuple[int, int]]]]] = {
    "email": (OLD_EMAIL_RE, rules.iter_emails),
    "upi": (OLD_UPI_RE, rules.iter_upis),
}
HANDWRITTEN = [
    "",
    "@",
    "a@b",
    "a@b.c",
    "priya.nair@example.com",
    "priya.nair@example.com, ravi@okaxis and x@y.z.",
    "ravi.k@okaxis",
    "ravi.k@okaxis.",
    "ravi.k@okaxis.in",
    "a@b@c.d@e.f",
    "x@@y.z",
    "..@ab",
    "a@ab-",
    "a.b@ab@cd",
    "ab@cd ef@gh",
    "é" + "ab@cd",
    "9ab@cd",
    "-ab@cd",
    "ab@cd.ef@gh.ij",
    "one@two.three" * 5,
    "word " * 50 + "name@bank",
]


@pytest.mark.parametrize("kind", sorted(SCANS))
def test_email_and_upi_scans_match_the_patterns_on_generated_strings(kind: str) -> None:
    old, scan = SCANS[kind]
    strings = [*HANDWRITTEN, *_fuzz("ab@.-_ 1Z", 6000, 24, seed=7), *_fuzz("a@.", 3000, 14, seed=8)]
    strings += list(_fuzz("abcxyz019@@..-_!é \n", 3000, 60, seed=9))
    strings += list(_fuzz("ab@ ._", 5000, 16, seed=10))
    matched = 0
    for text in strings:
        want = [m.span() for m in old.finditer(text)]
        assert list(scan(text)) == want, repr(text)
        matched += bool(want)
    assert matched > 500


@pytest.mark.parametrize("split", ["dev", "train"])
def test_email_and_upi_scans_match_the_patterns_on_the_letters(split: str) -> None:
    total = 0
    for text in _letters(split):
        for old, scan in SCANS.values():
            want = [m.span() for m in old.finditer(text)]
            assert list(scan(text)) == want
            total += len(want)
    assert total > 0


def test_the_module_patterns_are_still_the_earlier_email_and_upi_patterns() -> None:
    # iter_emails and iter_upis are compared with these copies; the module constants must not drift either
    assert rules.EMAIL_RE.pattern == OLD_EMAIL_RE.pattern
    assert rules.UPI_RE.pattern == OLD_UPI_RE.pattern


def test_hold_email_like_check_gives_the_same_answer() -> None:
    strings = [*HANDWRITTEN, *_fuzz("ab@.-_ 1Z%+", 6000, 20, seed=11), *_fuzz("a@. ", 2000, 10, seed=12)]
    seen = {True: 0, False: 0}
    for text in strings:
        want = OLD_EMAIL_LIKE.search(text) is not None
        assert (hold._EMAIL_LIKE.search(text) is not None) == want, repr(text)
        seen[want] += 1
    assert min(seen.values()) > 500
    for split in ("dev", "train"):
        for text in _letters(split):
            assert (hold._EMAIL_LIKE.search(text) is not None) == (OLD_EMAIL_LIKE.search(text) is not None)


# ------------------------------------------------------------------ the two list scans
def test_account_cue_lookup_gives_the_same_answer() -> None:
    rng = random.Random(3)
    seen = {True: 0, False: 0}
    for _ in range(4000):
        spans: list[tuple[int, int]] = []
        pos = 0
        for _ in range(rng.randint(0, 6)):  # in order, not overlapping, as finditer gives them
            start = pos + rng.randint(0, 6)
            end = start + rng.randint(1, 8)
            spans.append((start, end))
            pos = end
        starts = [a for a, _ in spans]
        for _ in range(8):
            start = rng.randint(0, pos + 4)
            end = start + rng.randint(1, 12)
            want = _old_inside_or_around(spans, start, end)
            assert rules.inside_or_around(spans, starts, start, end) == want, (spans, start, end)
            seen[want] += 1
    assert min(seen.values()) > 1000


def test_third_line_lookup_gives_the_same_answer() -> None:
    strings = [*_fuzz("ab \n", 4000, 16, seed=5), "", "\n", "\n\n", "\n\n\n", "a\nb\nc", "a\nb\nc\nd"]
    found = 0
    for text in strings:
        for pos in range(len(text) + 1):
            want = _old_third_line_after(text, pos)
            assert rules.third_line_after(text, pos) == want, (text, pos)
            found += want is not None
    assert found > 500


def _old_cue_sentence_ends(text: str) -> list[tuple[int, int]]:
    out = []
    for cm in rules.ADDRESS_CUE_RE.finditer(text):
        end_m = re.search(r"\.(?:\s|$)|\n| kar dijiye| कर दें", text[cm.end() :])
        out.append((cm.end(), cm.end() + (end_m.start() if end_m else min(100, len(text) - cm.end()))))
    return out


def test_address_cue_sentence_ends_are_the_same() -> None:
    rng = random.Random(13)
    parts = ["address is ", "live at ", "12 MG Road", ". ", ".", "\n", " kar dijiye", "x" * 30, " ", "Adresse ", "a.b"]
    with_cue = 0
    for _ in range(4000):
        text = "".join(rng.choice(parts) for _ in range(rng.randint(0, 12)))
        want = _old_cue_sentence_ends(text)
        assert rules.cue_sentence_ends(text) == want, repr(text)
        with_cue += bool(want)
    assert with_cue > 1000
    for split in ("dev", "train"):
        for text in _letters(split):
            assert rules.cue_sentence_ends(text) == _old_cue_sentence_ends(text)
