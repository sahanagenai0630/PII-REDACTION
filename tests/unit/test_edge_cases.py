"""The edge cases found in the 26 Nov review, one test group each. All values are synthetic."""

from __future__ import annotations

import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from contracts.api import HoldReason
from contracts.entities import EntityType
from contracts.span import Lang, Source, Span
from idformats import eu, india
from pipeline import llm, rules
from pipeline.detect import detect
from pipeline.hold import decide, leftover_scan
from pipeline.model import CHUNK_CHARS, _chunks
from pipeline.normalise import normalise
from pipeline.tokenise import Scope, redact, restore

ROOT = Path(__file__).resolve().parents[2]
DEVANAGARI = str.maketrans("0123456789", "०१२३४५६७८९")


def _span(text: str, value: str, etype: EntityType, score: float = 0.95, source: Source = Source.RULE) -> Span:
    start = text.index(value)
    return Span(
        start=start,
        end=start + len(value),
        type=etype,
        text=value,
        source=source,
        score=score,
        lang=Lang.EN,
        validated=None,
    )


# ---- 1. digits from other scripts ----------------------------------------------------------


def test_normaliser_maps_devanagari_digits_one_to_one() -> None:
    norm = normalise("आधार ७३९४")
    assert norm.text == "आधार 7394"
    assert norm.span(5, 9) == (5, 9)


def test_aadhaar_written_in_devanagari_digits_is_masked() -> None:
    aadhaar = india.generate_aadhaar(random.Random(11))
    written = f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}".translate(DEVANAGARI)
    text = f"मेरा आधार नंबर {written} है।"
    spans, _ = detect(text, "A", "hi")
    hits = [s for s in spans if s.type == EntityType.AADHAAR]
    assert len(hits) == 1 and hits[0].text == written and hits[0].validated is True


def test_full_width_digits_are_masked_as_phone() -> None:
    phone = "+91 98450 12763".translate(str.maketrans("0123456789", "０１２３４５６７８９"))
    spans, _ = detect(f"Call me on {phone} please.", "A", "en")
    assert any(s.type == EntityType.PHONE_IN and s.text == phone for s in spans)


# ---- 2. long letters reach the model in pieces that cover everything -----------------------


def test_model_chunks_cover_a_long_thread_exactly_once() -> None:
    line = "Dear team, my name is Asha Verma and I wrote about my account last week again.\n"
    text = line * 120 + "x" * (CHUNK_CHARS * 3) + "\nRegards, Asha Verma\n"
    chunks = _chunks(text)
    assert "".join(c for _, c in chunks) == text
    pos = 0
    for off, c in chunks:
        assert off == pos and len(c) <= CHUNK_CHARS * 1.5
        pos += len(c)


# ---- 3. placeholder injection --------------------------------------------------------------


def test_placeholder_typed_into_the_letter_is_never_restored_to_a_real_value() -> None:
    text = "Please forward this to [NAME_1]. I am Rajesh Kumar."
    red = redact(text, [_span(text, "Rajesh Kumar", EntityType.NAME)])
    assert red.span_tokens == ["[NAME_2]"]
    assert red.redacted_text == "Please forward this to [NAME_1]. I am [NAME_2]."
    r = restore("Dear [NAME_2], we have forwarded it to [NAME_1].", red.mapping)
    assert r.restored_text == "Dear Rajesh Kumar, we have forwarded it to [NAME_1]."
    assert r.invented == ["[NAME_1]"] and r.restored == ["[NAME_2]"]


def test_tolerant_forms_restore_but_prose_is_left_alone() -> None:
    mapping = {"[NAME_1]": "Rajesh Kumar", "[CLAIM_1]": "CLM-2025-004817"}
    r = restore("Dear name_1 and [ NAME-1 ], about claim 1 of 2 and [CLAIM 1].", mapping)
    assert r.restored_text == "Dear Rajesh Kumar and Rajesh Kumar, about claim 1 of 2 and CLM-2025-004817."


def test_placeholder_without_number_is_ambiguous_never_guessed() -> None:
    r = restore("Dear [NAME], thank you.", {"[NAME_1]": "Rajesh Kumar", "[NAME_2]": "Sunita Rao"})
    assert r.ambiguous == ["[NAME]"] and r.restored_text == "Dear [NAME], thank you."


def test_letters_in_one_prompt_group_share_numbering() -> None:
    scope = Scope()
    a, b = "From Rajesh Kumar.", "From Sunita Rao, wife of Rajesh Kumar."
    ra = redact(a, [_span(a, "Rajesh Kumar", EntityType.NAME)], scope)
    rb = redact(b, [_span(b, "Sunita Rao", EntityType.NAME), _span(b, "Rajesh Kumar", EntityType.NAME)], scope)
    assert ra.span_tokens == ["[NAME_1]"] and rb.span_tokens == ["[NAME_2]", "[NAME_1]"]


# ---- 5. nested entities: the outer span covers the inner one -------------------------------


def test_name_inside_an_email_is_covered_by_the_email_mask() -> None:
    spans, _ = detect("Write to rajesh.kumar@example.com today.", "A", "en")
    assert [s.type for s in spans] == [EntityType.EMAIL]


# ---- 7. logs from our own code carry no values (checked again in the gateway tests) --------


def test_egress_error_message_names_types_only() -> None:
    pan = india.generate_pan(random.Random(3))
    with pytest.raises(llm.EgressBlocked) as e:
        llm.egress_guard(f"PAN {pan}")
    assert pan not in str(e.value) and e.value.types == ["PAN"]


# ---- 8. Verhoeff look-alikes and checksum failures -----------------------------------------


def test_transaction_number_that_passes_verhoeff_is_not_an_aadhaar() -> None:
    rng = random.Random(5)
    while True:  # a 12-digit number that happens to pass Verhoeff
        n = str(rng.randint(2 * 10**11, 10**12 - 1))
        if india.validate_verhoeff(n):
            break
    spans, _ = detect(f"Transaction reference {n} failed.", "A", "en")
    assert not any(s.type == EntityType.AADHAAR for s in spans)
    assert "long_digit_run" in leftover_scan(f"Transaction reference {n} failed.")


def test_twelve_digits_failing_verhoeff_without_a_cue_hold_the_letter() -> None:
    n = india.generate_aadhaar(random.Random(9))
    bad = n[:-1] + str((int(n[-1]) + 1) % 10)
    decision = decide([], f"Ref {bad} attached.", Lang.EN)
    assert decision.held and HoldReason.UNVALIDATED_SHAPE_NO_CUE in decision.reasons


# ---- hold logic and egress guard -----------------------------------------------------------


def test_clean_redacted_letter_is_not_held() -> None:
    text = "I am [NAME_1], PAN [PAN_1], call [PHONE_1]."
    assert decide([], text, Lang.EN).held is False


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("my pan is abcde1234f", "pan_shape"),
        ("mail me at someone@example.com", "email_or_upi_like"),
        ("as Mr Sharma said", "title_then_capitalised_word"),
        ("order 4521 8890 12", "long_digit_run"),
    ],
)
def test_leftover_scan_kinds(text: str, kind: str) -> None:
    assert kind in leftover_scan(text)


def test_uncertain_model_span_and_low_hinglish_name_confidence_hold() -> None:
    text = "Mera naam Rohit hai"
    low = _span(text, "Rohit", EntityType.NAME, score=0.6, source=Source.MODEL)
    reasons = decide([low], "Mera naam [NAME_1] hai", Lang.HI_LATN).reasons
    assert HoldReason.UNCERTAIN_BAND in reasons and HoldReason.HINGLISH_LOW_CONFIDENCE in reasons


def test_egress_guard_blocks_shape_only_ids_too() -> None:
    with pytest.raises(llm.EgressBlocked):
        llm.egress_guard("PAN ABCDE1234F")  # the brief's example: fails the holder-type check
    llm.egress_guard("I am [NAME_1], PAN [PAN_1].")  # placeholders pass


def test_gemini_is_refused_without_synthetic_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNTHETIC_ONLY", "false")
    with pytest.raises(llm.SyntheticOnlyRequired):
        llm.complete("draft_reply", "Dear [NAME_1]", provider="gemini")


def test_ollama_falls_back_to_an_installed_qwen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "OLLAMA_MODEL", "qwen3.5:4b")
    monkeypatch.setattr(llm, "_get", lambda url: {"models": [{"name": "llama3:8b"}, {"name": "qwen3.5:2b"}]})
    assert llm.ollama_model() == "qwen3.5:2b"
    monkeypatch.setattr(llm, "_get", lambda url: None)  # busy: status call timed out
    assert llm.ollama_model() == "qwen3.5:2b"  # seen working moments ago, so still used
    llm._LAST_OLLAMA = None
    monkeypatch.setattr(llm, "_get", lambda url: {"models": [{"name": "llama3:8b"}]})
    assert llm.ollama_model() is None


# ---- German tax IDs that break only the repetition rule ------------------------------------


def test_de_taxid_with_three_in_a_row_is_masked_as_shape_only() -> None:
    first_ten = "1112345678"
    idnr = first_ten + eu.de_taxid_check_digit(first_ten)
    hits = [s for s in rules.detect_ids(f"Steuer-ID {idnr}", "de") if s.type == "DE_TAXID"]
    assert len(hits) == 1 and hits[0].validated is False


# ---- the sealed test split -----------------------------------------------------------------


def test_generator_refuses_to_overwrite_the_test_split(tmp_path: Path) -> None:
    (tmp_path / "test.jsonl").write_text("sealed\n", encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "datagen.generate", "--n", "5", "--out", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0 and "refusing" in proc.stderr
    assert (tmp_path / "test.jsonl").read_text(encoding="utf-8") == "sealed\n"


def test_evaluation_refuses_the_test_split(monkeypatch: pytest.MonkeyPatch) -> None:
    from eval.guard import SealedSplitError
    from evaluation.run import load

    monkeypatch.delenv("ALLOW_TEST_SPLIT", raising=False)
    with pytest.raises(SealedSplitError):
        load("test")


def test_placeholder_with_a_label_we_never_use_is_flagged_as_invented() -> None:
    r = restore("Please reply by [DATE_1] about [NAME_1].", {"[NAME_1]": "Priya Rao"})
    assert r.restored_text == "Please reply by [DATE_1] about Priya Rao."
    assert r.invented == ["[DATE_1]"] and r.restored == ["[NAME_1]"]


@pytest.mark.parametrize(
    "text",
    [
        "Für die Bestellung OD{n} wurde abgebucht.",
        "pour la commande OD{n}. Merci",
        "por el pedido OD{n}. Gracias",
        "ऑर्डर OD{n} के लिए",
    ],
)
def test_order_numbers_glued_to_letters_are_not_aadhaar_but_are_held(text: str) -> None:
    rng = random.Random(21)
    while True:
        n = str(rng.randint(2 * 10**11, 10**12 - 1))
        if india.validate_verhoeff(n):
            break
    letter = text.format(n=n)
    assert not any(s.type == "AADHAAR" for s in rules.detect_ids(letter))
    assert "aadhaar_shape_checksum_failed" in leftover_scan(letter) or "long_digit_run" in leftover_scan(letter)


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("Please credit my account number 9845012763 today.", "[ACCT_1]"),
        ("My a/c no. 9845012763, please check.", "[ACCT_1]"),
        ("Mera khata 9845012763 hai.", "[ACCT_1]"),
        ("Please credit my account number 98450 12763 today.", "[ACCT_1]"),
        ("My a/c no. 98450-12763, please check.", "[ACCT_1]"),
        ("Call me on 9845012763 about my account.", "[PHONE_1]"),
        ("My mobile number is 9845012763.", "[PHONE_1]"),
        ("Reach me at +91 98450 12763 regarding account ending 4521.", "[PHONE_1]"),
    ],
)
def test_account_cue_decides_between_account_and_phone(text: str, label: str) -> None:
    # rules only, so CI needs no model download; system C was checked by hand on 26 Nov (same labels)
    spans, _ = detect(text, "A", "en")
    red = redact(text, spans)
    assert "98450" not in red.redacted_text and "12763" not in red.redacted_text  # every digit masked
    assert label in red.redacted_text


@pytest.mark.parametrize(
    "text",
    ["savings account 3588 1399 8697 hai.", "account number 4111 1111 1111 1111 please", "a/c 358813998697."],
)
def test_account_cue_before_an_aadhaar_or_card_shape_masks_the_whole_number_as_account(text: str) -> None:
    spans, _ = detect(text, "A", "en")
    red = redact(text, spans)
    assert "[ACCT_1]" in red.redacted_text
    assert not re.search(r"\d{3}", red.redacted_text)  # no digits left behind


def test_hybrid_drops_model_ids_without_the_id_shape() -> None:
    from pipeline.detect import _has_id_shape

    assert not _has_id_shape("PAN", "SR12345678")  # ticket number the model called a PAN
    assert not _has_id_shape("PAN", "123456789012")  # transaction number the model called a PAN
    assert _has_id_shape("PAN", "AKRPK4821M") and _has_id_shape("PAN", "AKRPK4O21M")  # OCR O for 0
    assert _has_id_shape("AADHAAR", "3588 1399 8697") and not _has_id_shape("AADHAAR", "3588 1399")
    assert _has_id_shape("NAME", "anything")  # types without a fixed format are not checked
