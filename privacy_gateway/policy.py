"""Policy: what a team chooses to mask, to leave visible, and to add on top of the built-in detectors.

    from privacy_gateway import EntityType, Gateway, Policy

    policy = Policy(
        allow=("support@bank.example",),                          # your own address: not private
        deny=((re.compile(r"\\bPRJ-[A-Z]{4}\\b"), EntityType.CLAIM_NO),),  # an internal code to hide
    )
    gw = Gateway("rules", policy=policy)

Without a policy the gateway masks every type it knows. A policy only ever applies to the gateway it
is given to, and it is applied after detection and before the placeholders are written:

- `mask`: the entity types to mask. A detection of any other type is left visible. None means all.
- `allow`: values that are not private here (a public support address, the company's own number).
  A string matches a detected value that is equal to it, ignoring case; a compiled pattern must
  match the whole detected value.
- `deny`: (value or pattern, type) pairs that are always masked as that type, wherever they occur.
- `extra_detectors`: your own detectors, called as `detector(text, lang)` and returning `Span`s with
  offsets into `text`.

A deny match or an extra detector's span is always masked whole. Where it overlaps something the
gateway already found (a deny value that contains a phone number), the two are joined into one span
that covers both and takes the type of the longer one. One that lies inside a detected span adds
nothing and is dropped.

Leaving something visible is a decision the caller makes and owns: the hold logic and the outgoing
check stop looking at exactly those types and values, and still look at everything else.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from privacy_gateway.contracts.entities import MASKED, EntityType
from privacy_gateway.contracts.span import Lang, Source, Span

__all__ = ["Policy"]

Matcher = str | re.Pattern[str]
Detector = Callable[[str, str], list[Span]]


@dataclass(frozen=True)
class Policy:
    mask: frozenset[EntityType] | None = None
    allow: tuple[Matcher, ...] = ()
    deny: tuple[tuple[Matcher, EntityType], ...] = ()
    extra_detectors: tuple[Detector, ...] = ()

    def __post_init__(self) -> None:
        # Lists and sets are accepted and frozen here, so a policy cannot change under a running gateway.
        if self.mask is not None:
            object.__setattr__(self, "mask", frozenset(EntityType(t) for t in self.mask))
        if isinstance(self.allow, (str, re.Pattern)):
            raise TypeError("allow must be a tuple of strings or compiled patterns, not a single value")
        object.__setattr__(self, "allow", tuple(self.allow))
        for entry in self.allow:
            if not isinstance(entry, (str, re.Pattern)) or entry == "":
                raise TypeError("each allow entry must be a non-empty string or a compiled pattern")
        deny = []
        for pair in self.deny:
            if not (isinstance(pair, tuple) and len(pair) == 2):
                raise TypeError("each deny entry must be a (value or pattern, EntityType) pair")
            matcher, etype = pair[0], EntityType(pair[1])
            if not isinstance(matcher, (str, re.Pattern)) or matcher == "":
                raise TypeError("each deny entry must start with a non-empty string or a compiled pattern")
            if etype not in MASKED:
                raise ValueError(f"{etype.value} is never masked, so it cannot be a deny type")
            deny.append((matcher, etype))
        object.__setattr__(self, "deny", tuple(deny))
        object.__setattr__(self, "extra_detectors", tuple(self.extra_detectors))
        if not all(callable(d) for d in self.extra_detectors):
            raise TypeError("each extra detector must be callable as detector(text, lang)")

    # ------------------------------------------------------------ questions the gateway asks
    def masks(self, etype: EntityType | str) -> bool:
        """Is this type masked under the policy?"""
        return self.mask is None or EntityType(etype) in self.mask

    def allows(self, value: str) -> bool:
        """Is this exact detected value on the allow list?"""
        folded = value.casefold()
        for entry in self.allow:
            if isinstance(entry, str):
                if entry.casefold() == folded:
                    return True
            elif entry.fullmatch(value):
                return True
        return False

    def apply(self, text: str, spans: list[Span], lang: str) -> tuple[list[Span], list[tuple[int, int]]]:
        """The spans to mask under this policy, and the ranges the policy deliberately left visible.

        The second value is what the hold logic must not look at: the detections dropped by `mask`
        or `allow`, plus every other occurrence of an allowed literal string.
        """
        kept: list[Span] = []
        visible: list[tuple[int, int]] = []
        for s in spans:
            if not self.masks(s.type) or self.allows(s.text):
                visible.append((s.start, s.end))
            else:
                kept.append(s)
        for entry in self.allow:
            if isinstance(entry, str):
                visible.extend(m.span() for m in re.finditer(re.escape(entry), text, re.I))

        language = Lang(lang)
        added: list[Span] = []
        for matcher, etype in self.deny:
            pattern = re.compile(re.escape(matcher), re.I) if isinstance(matcher, str) else matcher
            for m in pattern.finditer(text):
                if m.end() > m.start():
                    added.append(
                        Span(
                            start=m.start(),
                            end=m.end(),
                            type=etype,
                            text=m.group(0),
                            source=Source.RULE,
                            score=1.0,
                            lang=language,
                        )
                    )
        for detector in self.extra_detectors:
            for s in detector(text, lang):
                # A span that points at the wrong place would mask the wrong characters and leave the
                # private ones visible, so it is refused, not repaired. The message carries no text.
                if not isinstance(s, Span) or s.end > len(text) or not s.matches(text):
                    raise ValueError("an extra detector returned a span whose offsets do not match the text")
                if s.type not in MASKED:
                    raise ValueError(f"an extra detector returned {s.type.value}, a type that is never masked")
                added.append(s)
        if added:
            kept = _join(text, kept + added)
        kept.sort(key=lambda s: s.start)
        return kept, visible


def _join(text: str, spans: list[Span]) -> list[Span]:
    """Join overlapping spans so each character is covered once and nothing a span covered is lost.

    A group of overlapping spans becomes one span over all of them. It keeps the type, source and
    score of its longest member (the earliest on a tie); a span that lies inside another is absorbed.
    """
    out: list[Span] = []
    best: Span | None = None  # the longest member of the group being built
    for s in sorted(spans, key=lambda x: (x.start, -x.end)):
        if best is None or s.start >= out[-1].end:
            out.append(s)
            best = s
            continue
        last = out[-1]
        if s.end - s.start > best.end - best.start:
            best = s
        if s.end > last.end or best is not last:
            end = max(last.end, s.end)
            out[-1] = best.model_copy(update={"start": last.start, "end": end, "text": text[last.start : end]})
    return out
