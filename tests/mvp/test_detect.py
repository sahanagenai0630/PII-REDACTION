"""MVP detection (rules-only here: use_model=False). Global IDs, partial numbers, custom terms, decoys left alone."""

from __future__ import annotations

from mvp.detect import detect_mvp, global_rules
from mvp.terms import TermStore

US_UK = (
    "Hello, this is about my account. SSN 219-09-9999, routing number 021000021, sort code 20-00-00.\n"
    "NI number QQ 12 34 56 C. Call (415) 555-0134 or 07700 900456. I live at 1428 Elm Street, Springfield.\n"
    "Card ending 4521 and a/c XX7788. My order 55512 cost $450 on 12/03/2024."
)


def _found(text: str, store: TermStore | None = None) -> dict[str, list[str]]:
    d = detect_mvp(text, "en", store=store, use_model=False)
    out: dict[str, list[str]] = {}
    for s in d.spans:
        out.setdefault(s.type.value, []).append(text[s.start : s.end])
    return out


def test_global_ids_are_masked() -> None:
    f = _found(US_UK)
    assert f["SSN"] == ["219-09-9999"]
    assert f["ROUTING_NO"] == ["021000021"]
    assert f["SORT_CODE"] == ["20-00-00"]
    assert f["UK_NINO"] == ["QQ 12 34 56 C"]  # never-issued prefix: masked on shape (fail closed)
    assert set(f["PHONE_INTL"]) == {"(415) 555-0134", "07700 900456"}
    assert any("Elm Street" in a for a in f["ADDRESS"])


def test_partial_numbers_cover_mask_characters() -> None:
    f = _found(US_UK)
    assert "4521" in f["CARD"]
    assert "XX7788" in f["ACCOUNT_NO"]


def test_amounts_dates_and_order_numbers_stay_visible() -> None:
    d = detect_mvp(US_UK, "en", use_model=False)
    masked = "".join(US_UK[s.start : s.end] for s in d.spans)
    for keep in ("$450", "12/03/2024", "55512"):
        assert keep not in masked


def test_custom_terms_become_custom_spans(store: TermStore) -> None:
    text = "My Wealth Elite Current account was handled by EMP-004211."
    d = detect_mvp(text, "en", store=store, use_model=False)
    customs = [
        (text[s.start : s.end], c) for s, c in zip(d.spans, d.categories, strict=True) if s.type.value == "CUSTOM"
    ]
    assert ("Wealth Elite Current", "Internal account type") in customs
    assert ("EMP-004211", "Employee ID") in customs
    assert d.layer_counts.get("custom_terms") == 2


def test_offsets_point_into_original_text_after_normalising() -> None:
    text = "Zero​width then SSN 219-09-9999 here"
    d = detect_mvp(text, "en", use_model=False)
    (s,) = [x for x in d.spans if x.type.value == "SSN"]
    assert text[s.start : s.end] == "219-09-9999"


def test_pronoun_is_never_a_name() -> None:
    d = detect_mvp("Hi, I'm angry about this.", "en", use_model=False)
    assert all(s.type.value != "NAME" for s in d.spans)


def test_unvalidated_nine_digits_without_cue_are_not_ssn() -> None:
    assert [s for s in global_rules("Invoice 123456789 attached.") if s.type == "SSN"] == []


def test_poc_ids_still_found() -> None:
    f = _found("PAN ABCDE1234F and IBAN DE89 3704 0044 0532 0130 00")
    assert f["PAN"] == ["ABCDE1234F"]
    assert f["IBAN"]


def test_role_words_alone_are_not_names() -> None:
    from mvp.detect import NOT_NAMES

    assert {"staff", "agent", "manager"} <= NOT_NAMES
    assert "rebecca" not in NOT_NAMES


def test_name_after_sign_off_is_masked() -> None:
    text = "Please update my address.\nBest,\nSofia\n"
    f = _found(text)
    assert f.get("NAME") == ["Sofia"]
    assert "NAME" not in _found("Thanks,\nTeam")  # a role word is not a name
