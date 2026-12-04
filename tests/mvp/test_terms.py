"""Custom terms: matching, editing, ReDoS guard, file upload parsing, persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from mvp.terms import TermsError, TermStore, check_pattern, parse_terms_table


def test_seed_terms_match_whole_words_case_insensitive(store: TermStore) -> None:
    text = "I moved to platinum plus savings. Emp EMP-123456 helped. Project Falconry is not a match."
    hits = store.find(text)
    cats = sorted(h.category for h in hits)
    assert cats == ["Employee ID", "Internal account type"]
    assert all(text[h.start : h.end].lower() != "project falconry" for h in hits)


def test_upsert_delete_and_persist(tmp_path: Path) -> None:
    path = tmp_path / "t.yaml"
    s = TermStore(path=path)
    v0 = s.version
    s.upsert({"name": "Branch codes", "terms": ["Harbour Point Branch"], "patterns": [r"BR-\d{4}"]})
    assert s.version > v0
    assert path.exists()
    again = TermStore(path=path)
    assert any(c.name == "Branch codes" for c in again.categories())
    assert [h.category for h in again.find("Ask at BR-0042.")] == ["Branch codes"]
    assert again.delete("branch codes")
    assert not again.delete("branch codes")


def test_names_must_be_unique(store: TermStore) -> None:
    with pytest.raises(TermsError):
        store.replace_all([{"name": "A", "terms": ["xx"]}, {"name": "a", "terms": ["yy"]}])


@pytest.mark.parametrize(
    "pattern",
    [r"(a+)+$", r"(\w*)*x", r"(.+)+", "a" * 201, r"(", r"x*"],
)
def test_dangerous_or_invalid_patterns_are_refused(pattern: str) -> None:
    with pytest.raises(TermsError):
        check_pattern(pattern)


def test_terms_too_short_refused(store: TermStore) -> None:
    with pytest.raises(TermsError):
        store.upsert({"name": "Bad", "terms": ["x"]})


def test_add_terms_counts_only_new(store: TermStore) -> None:
    assert store.add_terms("Products", ["Gold Saver", "gold saver", "Silver Saver"]) == 2
    assert store.add_terms("Products", ["Silver Saver", "Bronze Saver"]) == 1


def test_parse_terms_table() -> None:
    rows = [["category", "term"], ["Products", "Gold Saver"], ["Products", "Silver Saver"], ["Codes", "ZX-1"]]
    assert parse_terms_table(rows) == {"Products": ["Gold Saver", "Silver Saver"], "Codes": ["ZX-1"]}
    assert parse_terms_table([["Alpha Plan"], ["Beta Plan"]]) == {"Uploaded terms": ["Alpha Plan", "Beta Plan"]}
    assert parse_terms_table([]) == {}


def test_disabled_category_does_not_match(store: TermStore) -> None:
    store.upsert({"name": "Off", "terms": ["Secret Thing"], "enabled": False})
    assert store.find("a Secret Thing here") == []
