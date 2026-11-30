"""Unicode normaliser that keeps an exact offset map back to the original text.

Detectors run on the normalised text; spans are mapped back so that
original[span.start:span.end] is always exactly the detected characters.

Digits from any script (Devanagari ०-९, Arabic-Indic, full-width ...) become ASCII 0-9, one
character for one character, so "आधार ७३९४ २६१८ ०५३३" is checked like "7394 2618 0533".
NFKC alone leaves Devanagari digits as they are, and the ID patterns only match 0-9.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

ZERO_WIDTH = {"​", "‌", "‍", "⁠", "﻿", "­"}


@dataclass(frozen=True)
class Normalised:
    text: str
    to_orig: list[int]  # to_orig[i] = original index of normalised char i; len == len(text) + 1

    def span(self, start: int, end: int) -> tuple[int, int]:
        """Map a normalised [start, end) to the original [start, end)."""
        o_start = self.to_orig[start]
        o_end = self.to_orig[end - 1] + 1 if end > start else o_start
        return o_start, o_end


def normalise(text: str) -> Normalised:
    out: list[str] = []
    mapping: list[int] = []
    for i, ch in enumerate(text):
        if ch in ZERO_WIDTH:
            continue
        if ch == " " or ch == " ":
            ch = " "
        if ord(ch) > 127 and unicodedata.decimal(ch, None) is not None:
            ch = str(unicodedata.decimal(ch))  # any script's digit -> ASCII digit, same length
        norm = unicodedata.normalize("NFKC", ch) if ord(ch) > 127 else ch
        for c in norm:
            out.append(c)
            mapping.append(i)
    mapping.append(len(text))
    return Normalised("".join(out), mapping)
