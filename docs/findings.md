# Findings: PII redaction before an LLM

Suraj · 26 Nov 2026 · measured on synthetic data only

> **Status, 30 Nov:** the test-split numbers below come from the 26 Nov run on earlier code. That run was
> **set aside** with the leads (archived in `docs/results/archive/`). They show the direction of the
> result, not final numbers. Current dev results, robustness and the final detection are in the POC README's
> [Results](poc/README.md#results); the final test numbers come from the single G3 run (`make final-run`).

## The question

Can a small, locally run detector catch personal data well enough to sit in front of an LLM, and does it
beat rules alone? Missing one value is a leak, so the main measure is **masked recall**: the share of
personal values fully replaced by placeholders.

## Short answer

- **The small model beats rules clearly on unseen wording**: 87.9% vs 68.7% masked recall.
- **The hybrid is best**: 93.4%. Rules handle structured IDs, using checksums; the model handles names,
  addresses and dates of birth.
- **It is not safe as the only safeguard yet.** In 23.7% of test letters at least one value still gets
  through. Before production use it needs a human review hold for uncertain letters and work on Hindi.

## What was tested

| | |
|---|---|
| Systems | **A** rules (regex, checksums, cue words) · **B** GLiNER multi-PII, ~300M params, zero-shot · **C** hybrid of A and B |
| Data | 2,000 synthetic letters in 6 languages, 18 identifier types, 35% hard cases ([dataset card](dataset_card.md)) |
| Test split | 392 letters built only from **sealed templates** the rules never saw; run once, no tuning afterwards |
| Dev split | 396 letters from the templates used to write and tune the rules |
| Hardware | Intel i7-8665U, 8 threads, 14 GB RAM, **CPU only** |

## Results (test split)

| | A · Rules | B · Model | C · Hybrid |
|---|---|---|---|
| Masked recall | 68.7% | 87.9% | **93.4%** |
| Character recall | 76.8% | 89.4% | **95.7%** |
| Precision | 97.9% | 94.5% | 96.5% |
| Letters with at least one leak | 83.7% | 38.8% | **23.7%** |
| Hard-case recall | 68.7% | 88.1% | **92.8%** |
| Latency per letter (CPU) | 1 ms | 470 ms | 471 ms |

### By identifier type (masked recall)

| Type | n | A | B | C |
|---|---|---|---|---|
| NAME | 841 | 35.3% | 88.9% | **89.9%** |
| ADDRESS | 149 | 85.9% | 83.2% | **93.3%** |
| DOB | 115 | 81.7% | 99.1% | **100%** |
| ACCOUNT_NO | 218 | 41.3% | **82.6%** | 78.9% |
| CARD | 141 | 85.1% | 84.4% | **90.1%** |
| PAN · AADHAAR · IFSC · UPI | 62 · 60 · 42 · 40 | 100% | 62–93% | **100%** |
| IBAN · DE_TAXID · FR_NIR · ES_DNI | 91 · 15 · 26 · 19 | 100% | 68–100% | **100%** |
| PHONE_IN · PHONE_EU · EMAIL | 139 · 108 · 138 | 100% | 92–100% | **100%** |
| POLICY_NO · CLAIM_NO | 68 · 79 | 100% | 78–82% | **100%** |

DE_TAXID, FR_NIR, ES_DNI, IFSC and UPI each have fewer than 50 test entities, so read those rows as low
confidence. CIs are in [results/archive/test_2026-11-26_set_aside.md](results/archive/test_2026-11-26_set_aside.md) (set aside; the final test run replaces it).

### By language (hybrid C)

| Language | Masked recall | Names | Letters with a leak |
|---|---|---|---|
| English | 98.6% | 97.8% | 6.9% |
| German | 98.9% | 100% | 6.4% |
| Spanish | 98.8% | 99.2% | 7.1% |
| French | 97.6% | 98.4% | 16.7% |
| Hinglish | 95.0% | 92.3% | 28.8% |
| **Hindi (Devanagari)** | **68.3%** | **51.1%** | **86.7%** |

## What we learned

1. **Rules overfit to the wording they were written for.** Rules score 99.1% on dev but 68.7% on test.
   The gap is almost entirely names (97.7% → 35.3%) and partial account numbers (100% → 41.3%), which rules
   can only find through cue phrases. Checksum-backed IDs stay at 100% on both splits. A rules-only filter
   would look excellent in a demo built from its own examples and fail on real letters.
2. **The model generalises but misses structured IDs.** GLiNER rarely depends on wording, but without
   checksums it misses or mislabels some IDs (IFSC 62%, UPI 68%, ES_DNI 68%).
3. **The hybrid gets both.** It has the best or tied-best recall on 17 of 18 types. On account numbers it is slightly below
   the model alone (78.9% vs 82.6%): in a few letters a rule span won the merge and the model's longer
   span was dropped. This was left as measured, not tuned after the test run.
4. **Hindi in Devanagari is the main weakness.** The model finds very few Devanagari names, and rules only
   find names after a handful of cue words. Hinglish is much better (95%) because the names are in
   Latin script.
5. **Precision stays high (96.5%).** Over-masking is mostly order and ticket numbers. That is a small cost:
   the LLM loses a reference number, but nothing leaks.

### Typical misses (hybrid, test split)

| Pattern | Example (synthetic) |
|---|---|
| Signature after an unfamiliar closing word | `Shukriya / Umang Mann / Mob …`, `-- / Lajita Mall`, `Amitiés / Thomas Boyer / 74 chemin …` |
| Devanagari names with no cue | `प्रेमा मेनन की ओर से यह शिकायत है`, `मेरे भाई गोतम राय कागज़ात देखते हैं` |
| Partial numbers in new phrasing | `account ke last 4 digit 7346 hain`, `खाते के अंतिम अंक 9042 हैं`, `card 0659 wala block hai`, `la cuenta acabada en 1722` |
| Names in key-value lines | `Customer name: Lajita Mall | Account: …` |

## LLM round trip

The LLM is chosen automatically, local first: Ollama with **Qwen3.5-4B**, then a llama.cpp server, then an
offline stub. Gemini is opt-in only. It was tried, but the free tier hit its quota (429) and "high demand"
errors (503).

| Model (CPU) | Time per reply | Language and role |
|---|---|---|
| llama.cpp Qwen3-1.7B Q4_K_M | 8–11 s | replied in English; rewrote the Hindi letter as the customer |
| Ollama Qwen3.5-0.8B | 10–15 s | right language, wrote as the customer |
| **Ollama Qwen3.5-4B** | 21–65 s | right language, written as the bank |

All 7 demo letters with Qwen3.5-4B (draft reply, summary, intent):

- no real value in any outgoing prompt or reply;
- the egress guard passed every time;
- no placeholders were invented, and every placeholder the LLM used was restored.

The LLM sometimes adds its own template fillers such as `[Bank Name]`. These are left as is, because they
are not one of our placeholders.

The round-trip utility study (original vs redacted letter through the same LLM, scored on intent
agreement and key-fact retention) was **not** run.

## Residual risk

- One in four letters can still leak a value through the hybrid alone, mostly names and partial account
  numbers. In Hindi it is most letters.
- Detection is measured on synthetic letters. Real correspondence will have formats and phrasing we did
  not generate.
- Placeholders are reversible, so the placeholder map is still **personal data under GDPR and the DPDP
  Act**. The vault (AES-256-GCM, 24 h expiry, in memory) is part of the design, not a compliance claim.
- Indirect identifiers (job title plus town, rare events) are out of scope.
- New ID formats or new phrasing (drift) need the evaluation re-run.

## Recommended next steps

1. **Hold uncertain letters for human review** (planned system D and review layer): any letter with
   Devanagari text, low-confidence spans, or a leftover-scan hit goes to a person before sending.
2. **Fine-tune the NER on the train split** (1,212 letters, 2,530 names), especially Hindi and Hinglish
   names, then re-measure on the sealed test split.
3. **More cue patterns for partial numbers and signatures**, written from the dev split only.
4. **Escalate uncertain spans to the local LLM** (Qwen3.5-4B is already running) as a second opinion.
5. **Validate on real letters inside a client-controlled environment** before any production decision.

## Not built (from the original plan)

System D (LLM escalation), B-LLM, human review hold, Postgres vault with restore roles and audit, the
network-isolation CI test, the `baseline_unredacted` round-trip utility study, robustness perturbation
sets, Gemini paraphrasing of the templates, and per-sentence language tagging.
