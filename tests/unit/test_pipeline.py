"""Unit tests for EU formats, rules detector, tokeniser/restorer, vault and egress guard (no model needed)."""

from __future__ import annotations

import random

import pytest

from privacy_gateway.contracts.entities import EntityType
from privacy_gateway.contracts.span import Lang, Source, Span
from privacy_gateway.idformats import eu, internal
from api import llm_providers as llm
from privacy_gateway.engine import rules
from privacy_gateway.engine.detect import raw_detect
from privacy_gateway.engine.normalise import normalise
from privacy_gateway.engine.tokenise import redact, restore
from privacy_gateway.engine.vault import Vault


@pytest.mark.parametrize("country", ["DE", "FR", "ES", "NL", "IT"])
def test_iban_roundtrip(country):
    rng = random.Random(1)
    for _ in range(50):
        v = eu.generate_iban(country, rng)
        assert eu.validate_iban(v)
    assert not eu.validate_iban("DE89 3704 0044 0532 0130 01")  # one digit off


def test_known_iban_vector():
    assert eu.validate_iban("DE89 3704 0044 0532 0130 00")
    assert eu.validate_iban("GB82WEST12345698765432")


def test_eu_national_ids():
    rng = random.Random(2)
    for _ in range(50):
        assert eu.validate_de_taxid(eu.generate_de_taxid(rng))
        assert eu.validate_fr_nir(eu.generate_fr_nir(rng))
        assert eu.validate_es_dni(eu.generate_es_dni(rng))
        assert eu.validate_es_dni(eu.generate_es_dni(rng, nie=True))
    assert eu.validate_es_dni("12345678Z")
    assert not eu.validate_es_dni("12345678A")


def test_internal_formats():
    rng = random.Random(3)
    for _ in range(30):
        assert internal.is_policy_no(internal.generate_policy_no(rng))
        assert internal.is_claim_no(internal.generate_claim_no(rng))


def _types(text, lang="en"):
    return {(text[s.start : s.end], s.type) for s in raw_detect(text, "A", lang)}


def test_rules_mask_brief_example():
    text = "Dear Rajesh Kumar, your PAN ABCDE1234F and account ending 4521 are linked."
    found = _types(text)
    assert ("ABCDE1234F", "PAN") in found  # masked on shape even though the holder-type check fails
    assert ("4521", "ACCOUNT_NO") in found
    assert ("Rajesh Kumar", "NAME") in found


def test_rules_aadhaar_split_and_decoy():
    found = _types("Aadhaar 3588 1399\n8697 please. Order total Rs 45,000 on 03/11/2026.")
    assert ("3588 1399\n8697", "AADHAAR") in found
    assert not any(t in ("AADHAAR", "CARD", "PHONE_IN") for _, t in found if _ != "3588 1399\n8697")


def test_rules_eu_letter():
    text = "mein Name ist Dr. Jörg Lindau, Konto DE42 9871 6897 6846 9788 09. Steuer-ID 51 465 908 531, Tel. +49 151 56413953."
    found = _types(text, "de")
    assert ("DE42 9871 6897 6846 9788 09", "IBAN") in found
    assert ("51 465 908 531", "DE_TAXID") in found
    assert ("+49 151 56413953", "PHONE_EU") in found
    assert ("Jörg Lindau", "NAME") in found


def test_rules_ignore_word_reference_as_claim():
    assert not any(t == "CLAIM_NO" for _, t in _types("The claim reference is pending, please check."))


def test_normalise_offsets():
    text = "PAN​ ABCPK1234F"
    n = normalise(text)
    i = n.text.index("ABCPK1234F")
    s, e = n.span(i, i + 10)
    assert text[s:e] == "ABCPK1234F"


def _span(text, sub, etype):
    i = text.index(sub)
    return Span(start=i, end=i + len(sub), type=etype, text=sub, source=Source.RULE, score=0.9, lang=Lang.EN)


def test_tokenise_same_value_same_placeholder_and_restore():
    text = "I am Rajesh Kumar, phone +91 98450 12763. Mera naam Rajesh Kumar hai."
    first = _span(text, "Rajesh Kumar", EntityType.NAME)
    j = text.rindex("Rajesh Kumar")
    second = Span(
        start=j, end=j + 12, type=EntityType.NAME, text="Rajesh Kumar", source=Source.MODEL, score=0.9, lang=Lang.EN
    )
    phone = _span(text, "+91 98450 12763", EntityType.PHONE_IN)
    red = redact(text, [phone, second, first])
    assert red.redacted_text == "I am [NAME_1], phone [PHONE_1]. Mera naam [NAME_1] hai."
    assert red.mapping == {"[NAME_1]": "Rajesh Kumar", "[PHONE_1]": "+91 98450 12763"}
    r = restore("Dear name_1, we will call [PHONE 1]. Also [NAME_7].", red.mapping)
    assert r.restored_text == "Dear Rajesh Kumar, we will call +91 98450 12763. Also [NAME_7]."
    assert r.invented == ["[NAME_7]"]
    assert r.unrestored == []


def test_vault_encrypts_and_expires():
    v = Vault(ttl=3600)
    rid = v.put({"[PAN_1]": "ABCPK1234F"})
    assert v.get(rid) == {"[PAN_1]": "ABCPK1234F"}
    assert b"ABCPK1234F" not in v._store[rid][2]
    expired = Vault(ttl=-1)
    rid2 = expired.put({"[PAN_1]": "X"})
    assert expired.get(rid2) is None


def test_egress_guard_blocks_leftover_ids():
    with pytest.raises(llm.EgressBlocked):
        llm.egress_guard("Dear [NAME_1], your PAN ABCPK1234F is noted.")
    llm.egress_guard("Dear [NAME_1], your PAN [PAN_1] is noted.")  # no exception


def test_rules_detect_runs_on_all_sample_letters():
    import json
    from pathlib import Path

    samples = json.loads(
        (Path(__file__).resolve().parents[2] / "app" / "static" / "samples.json").read_text(encoding="utf-8")
    )
    for s in samples:
        assert rules.detect(s["text"], s["lang"])


def test_local_provider_strips_think_and_never_sees_raw_values(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"model": "qwen3-1.7b", "choices": [{"message": {"content": "<think>x</think>\nDear [NAME_1]"}}]}

    def fake_post(url, json, timeout):
        sent["body"] = json
        return Resp()

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    reply, provider = llm.complete("draft_reply", "I am [NAME_1], PAN [PAN_1].", provider="llamacpp")
    assert reply == "Dear [NAME_1]"
    assert provider == "llama.cpp:qwen3-1.7b"
    assert "[PAN_1]" in sent["body"]["messages"][1]["content"]
    with pytest.raises(llm.EgressBlocked):
        llm.complete("draft_reply", "I am [NAME_1], PAN ABCPK1234F.", provider="llamacpp")


def test_auto_provider_prefers_local_then_stub(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "ollama_available", lambda: True)
    assert llm.choose_provider() == "ollama"
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    monkeypatch.setattr(llm, "llamacpp_model", lambda: "qwen3-1.7b")
    llm._CHOICE = None  # the choice is cached for 20 s; clear it to test the order
    assert llm.choose_provider() == "llamacpp"
    monkeypatch.setattr(llm, "llamacpp_model", lambda: None)
    llm._CHOICE = None
    assert llm.choose_provider() == "stub"  # never silently switches to the external API


def test_a_busy_ollama_does_not_flip_the_provider_within_the_cache_window(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "ollama_available", lambda: True)
    assert llm.choose_provider() == "ollama"
    monkeypatch.setattr(llm, "ollama_available", lambda: False)  # status call timed out mid-reply
    monkeypatch.setattr(llm, "llamacpp_model", lambda: None)
    assert llm.choose_provider() == "ollama"
