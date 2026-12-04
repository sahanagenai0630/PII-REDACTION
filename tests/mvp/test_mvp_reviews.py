"""The review set used by the MVP evaluation: gold offsets must point at the values, and runs must repeat."""

from datagen.mvp_reviews import TEMPLATES, make_set


def test_gold_offsets_match_values() -> None:
    for rec in make_set(n=80, seed=3):
        for e in rec.entities:
            assert rec.text[e.start : e.end] == e.value


def test_same_seed_same_set() -> None:
    a = [(r.text, r.mood) for r in make_set(n=40, seed=5)]
    b = [(r.text, r.mood) for r in make_set(n=40, seed=5)]
    assert a == b


def test_every_template_is_used_and_labelled() -> None:
    recs = make_set(n=len(TEMPLATES), seed=1)
    assert {r.template for r in recs} == set(range(len(TEMPLATES)))
    assert {r.mood for r in recs} <= {"positive", "negative", "mixed", "neutral"}
