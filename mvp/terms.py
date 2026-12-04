"""Client-defined sensitive terms: load, validate, edit, match.

Source of truth is a YAML file. configs/custom_terms.yaml is the committed starting set; the admin
screen edits a working copy (CUSTOM_TERMS_PATH, default data/runtime/custom_terms.yaml, git-ignored),
so no code changes and no client list in git.

Safety:
- patterns are length-limited and refused if they nest quantifiers, a common cause of
  catastrophic backtracking ("(a+)+"). Only the restore role may edit them (api/mvp_router.py).
- the terms themselves are configuration, not personal data, but they are still never logged.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "configs" / "custom_terms.yaml"
MAX_PATTERN_CHARS = 200
MAX_TERM_CHARS = 120
MAX_TERMS = 2000
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)\s*[+*{]")


class TermsError(ValueError):
    """A category, term or pattern was refused. The message never contains the term itself."""


@dataclass
class Category:
    name: str
    terms: list[str] = field(default_factory=list)
    patterns: list[str] = field(default_factory=list)
    description: str | None = None
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"name": self.name, "enabled": self.enabled}
        if self.description:
            d["description"] = self.description
        if self.terms:
            d["terms"] = list(self.terms)
        if self.patterns:
            d["patterns"] = list(self.patterns)
        return d


@dataclass(frozen=True)
class TermHit:
    start: int
    end: int
    category: str
    how: str  # "term" | "pattern"


def check_pattern(p: str) -> re.Pattern[str]:
    if len(p) > MAX_PATTERN_CHARS:
        raise TermsError(f"pattern longer than {MAX_PATTERN_CHARS} characters")
    if _NESTED_QUANTIFIER.search(p):
        raise TermsError("pattern nests quantifiers, which can hang the matcher; simplify it")
    try:
        rx = re.compile(p)
    except re.error:
        raise TermsError("pattern is not a valid regular expression") from None
    if rx.search("") is not None:
        raise TermsError("pattern matches empty text")
    return rx


def _clean_category(raw: dict[str, Any]) -> Category:
    name = str(raw.get("name", "")).strip()
    if not name or len(name) > 60:
        raise TermsError("each category needs a name of 1 to 60 characters")
    terms = [" ".join(str(t).split()) for t in raw.get("terms") or [] if str(t).strip()]
    for t in terms:
        if len(t) > MAX_TERM_CHARS:
            raise TermsError(f"a term in '{name}' is longer than {MAX_TERM_CHARS} characters")
        if len(t) < 2:
            raise TermsError(f"a term in '{name}' is shorter than 2 characters")
    patterns = [str(p) for p in raw.get("patterns") or [] if str(p).strip()]
    for p in patterns:
        check_pattern(p)
    desc = raw.get("description")
    desc = " ".join(str(desc).split())[:80] if desc else None
    return Category(
        name=name,
        terms=sorted(set(terms), key=str.lower),
        patterns=patterns,
        description=desc,
        enabled=bool(raw.get("enabled", True)),
    )


class TermStore:
    """Thread-safe store of categories, backed by one YAML file."""

    def __init__(self, path: Path | None = None, seed: Path = DEFAULT_PATH) -> None:
        env = os.environ.get("CUSTOM_TERMS_PATH")
        self.path = path or (Path(env) if env else ROOT / "data" / "runtime" / "custom_terms.yaml")
        self.seed = seed
        self._lock = threading.Lock()
        self._categories: list[Category] = []
        self._compiled: list[tuple[str, re.Pattern[str], str]] = []
        self.version = 0
        self.reload()

    # ---- persistence ---------------------------------------------------------------
    def reload(self) -> None:
        src = self.path if self.path.exists() else self.seed
        data = yaml.safe_load(src.read_text(encoding="utf-8")) if src.exists() else {}
        cats = [_clean_category(c) for c in (data or {}).get("categories") or []]
        self._set(cats, save=False)

    def _set(self, cats: list[Category], save: bool) -> None:
        names = [c.name.lower() for c in cats]
        if len(names) != len(set(names)):
            raise TermsError("category names must be unique")
        if sum(len(c.terms) for c in cats) > MAX_TERMS:
            raise TermsError(f"more than {MAX_TERMS} terms in total")
        compiled: list[tuple[str, re.Pattern[str], str]] = []
        for c in cats:
            if not c.enabled:
                continue
            for t in sorted(c.terms, key=len, reverse=True):
                words = [re.escape(w) for w in t.split()]
                compiled.append((c.name, re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.I), "term"))
            for p in c.patterns:
                compiled.append((c.name, check_pattern(p), "pattern"))
        with self._lock:
            self._categories = cats
            self._compiled = compiled
            self.version += 1
            if save:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                body = {"categories": [c.to_dict() for c in cats]}
                self.path.write_text(
                    "# Working copy edited from the admin screen. Starting set: configs/custom_terms.yaml\n"
                    + yaml.safe_dump(body, sort_keys=False, allow_unicode=True),
                    encoding="utf-8",
                )

    # ---- reading -------------------------------------------------------------------
    def categories(self) -> list[Category]:
        with self._lock:
            return [Category(**vars(c)) for c in self._categories]

    def model_labels(self) -> dict[str, str]:
        """description -> category name, for categories the AI model should also look for."""
        with self._lock:
            return {c.description: c.name for c in self._categories if c.enabled and c.description}

    def find(self, text: str) -> list[TermHit]:
        with self._lock:
            compiled = list(self._compiled)
        hits: list[TermHit] = []
        for name, rx, how in compiled:
            for m in rx.finditer(text):
                if m.end() > m.start():
                    hits.append(TermHit(m.start(), m.end(), name, how))
        return hits

    # ---- editing (restore role only, enforced by the router) -----------------------
    def replace_all(self, raw_categories: list[dict[str, Any]]) -> None:
        self._set([_clean_category(c) for c in raw_categories], save=True)

    def upsert(self, raw: dict[str, Any]) -> None:
        new = _clean_category(raw)
        cats = [c for c in self.categories() if c.name.lower() != new.name.lower()]
        self._set([*cats, new], save=True)

    def delete(self, name: str) -> bool:
        cats = self.categories()
        keep = [c for c in cats if c.name.lower() != name.strip().lower()]
        if len(keep) == len(cats):
            return False
        self._set(keep, save=True)
        return True

    def add_terms(self, name: str, terms: list[str], description: str | None = None) -> int:
        """Add terms to a category (created if missing). Returns how many were new."""
        cats = self.categories()
        cat = next((c for c in cats if c.name.lower() == name.strip().lower()), None)
        before = set() if cat is None else {t.lower() for t in cat.terms}
        merged = {**{t.lower(): t for t in (cat.terms if cat else [])}}
        for t in terms:
            t = " ".join(str(t).split())
            if t:
                merged.setdefault(t.lower(), t)
        raw = cat.to_dict() if cat else {"name": name, "enabled": True}
        raw["terms"] = list(merged.values())
        if description and not raw.get("description"):
            raw["description"] = description
        self.upsert(raw)
        return len(set(merged) - before)


def parse_terms_table(rows: list[list[str]]) -> dict[str, list[str]]:
    """Rows from an uploaded CSV or Excel sheet -> {category: [terms]}.

    Two columns (category, term) with an optional header; a single column puts every term in
    "Uploaded terms".
    """
    out: dict[str, list[str]] = {}
    if not rows:
        return out
    first = [c.strip().lower() for c in rows[0]]
    if (
        first
        and first[0] in ("category", "type", "group")
        or (len(first) > 1 and first[1] in ("term", "terms", "value"))
    ):
        rows = rows[1:]
    for r in rows:
        cells = [str(c).strip() for c in r if str(c).strip()]
        if not cells:
            continue
        if len(cells) == 1:
            out.setdefault("Uploaded terms", []).append(cells[0])
        else:
            out.setdefault(cells[0][:60], []).append(cells[1])
    return out
