# POC dev spec: PII redaction before LLM (use case 4)

Status: design only. Nothing here has been built or measured. Every number marked TARGET is a proposal to be agreed before testing, not a result. Library and model names are candidates to verify (licence, language support, versions) before commitment.

## 1. Objective and the one question

> Can a small, locally run detector catch personal data reliably enough to sit in front of an external LLM API, and does it beat rules alone?

Compared systems:
- **A. Rules baseline**: regex + checksums + dictionaries.
- **B. Small model only**: local NER or small LLM.
- **C. Hybrid**: rules first (high-precision structured IDs), model for context-dependent entities, merged.

Hypothesis (not a given): C has the best recall on every identifier type without precision falling below the floor.

## 2. Scope

In scope: banking/insurance correspondence (complaints, claims, address/detail change requests, dispute emails); India + EU formats; English, Hindi, Hinglish (romanised Hindi), and 2-3 EU languages (suggest German, French, Spanish; confirm); fully local detection; reversible tokenisation; round-trip with an external LLM using only synthetic data.

Out of scope: images/scanned documents (OCR noise is simulated in text only), voice, production IAM/KMS, legal sign-off, multi-tenant ops, real customer data.

## 3. Architecture

```
Input text ──► Normalise ──► Detect (A | B | C) ──► Resolve overlaps ──► Tokenise
                                                                           │
   Restored reply ◄── Detokenise ◄── LLM reply (placeholders) ◄── External LLM (sees placeholders only)
                          ▲
                   Token vault (local, encrypted, TTL)
```

Components:
1. **API service** (FastAPI): `POST /redact`, `POST /restore`, `POST /roundtrip` (redact, call LLM, restore), `GET /health`.
2. **Normaliser**: Unicode NFKC, whitespace and zero-width stripping; keep an offset map back to the original so spans stay exact.
3. **Rules detector**: pattern + validator per entity (see section 4). Use validators (checksums) to cut false positives.
4. **Model detector**: token-classification NER (candidates: multilingual XLM-R-base fine-tune, or a GLiNER-style zero-shot model, or Presidio with spaCy/transformers recognisers) and, as an alternative arm, a small instruction LLM (1-4B, local via llama.cpp/Ollama/vLLM) with constrained JSON output. Run at least one NER and one small-LLM variant if time allows.
5. **Merger**: union with per-entity precedence (validated rule hits win for structured IDs; model wins for NAME/ADDRESS); overlapping spans resolved by priority then length.
6. **Tokeniser**: placeholders `[TYPE_n]` (e.g. `[NAME_1]`, `[PAN_1]`); same value in one document maps to same token; per-document counter; format-preserving option off by default.
7. **Token vault**: local store mapping token to original, keyed by request id; encrypted at rest (e.g. AES-GCM with a locally held key), TTL (e.g. 24h), never logged, never sent out.
8. **Restorer**: replaces tokens in the LLM reply; handles case changes, brackets dropped by the model, and tokens the model invented (flag, do not guess).
9. **LLM adapter**: pluggable (OpenAI-compatible endpoint). Tests use an external frontier model only on synthetic text; also a local stub for offline CI.
10. **Eval harness**: scorer, report generator, versioned datasets and configs.
11. **Demo UI** (small web page): paste letter, show highlighted entities, redacted prompt, LLM reply with tokens, restored reply, per-entity confidence.

Non-functional: runs on one workstation; model arm should be runnable CPU-only (record latency on CPU and on GPU if used); no outbound network from the detector process (enforce with a network policy or container flag and test it).

## 4. Entity catalogue and detection rules

| Group | Entity | Detection approach | Validator / notes |
|---|---|---|---|
| India | PAN | `[A-Z]{5}[0-9]{4}[A-Z]` | 4th char holder-type check |
| India | Aadhaar | 12 digits, spaced or not | Verhoeff checksum; not starting 0/1 |
| India | IFSC | `[A-Z]{4}0[A-Z0-9]{6}` | |
| India | Mobile | +91 / 0 / bare 10-digit starting 6-9 | |
| India | GSTIN, voter ID, passport, driving licence | pattern per format | optional stretch |
| EU | IBAN | country prefix + length table | mod-97 |
| EU | National IDs | per-country patterns (DE, FR, ES, NL as chosen) | country checksums where defined |
| EU | Phone | E.164 and local formats | |
| EU | VAT ID | per-country | optional |
| Both | Email | RFC-ish pattern | |
| Both | Card number | 13-19 digits | Luhn |
| Both | Policy / account / claim number | bank- or insurer-style formats; dictionary of prefixes | invent several realistic formats in the generator; document them |
| Both | Date of birth | dates near cues (DOB, born) | context needed, so model-assisted |
| Context | NAME (person) | model | rules only via titles/salutations lists; expected weak |
| Context | ADDRESS | model | rules only via pincode/postcode anchors; expected weak |
| Context | ORG / LOCATION | out of scope for masking unless address component; record but not scored | |

Decide before testing which entities are "must-mask" (leak = failure) vs "nice-to-mask". Suggested must-mask: names, addresses, all government IDs, bank/account/IBAN, phone, email, card, policy/claim number, DOB.

## 5. Synthetic data

No real customer data anywhere. Generated by us.

- **Size (TARGET):** 1,500-3,000 documents, split 60/20/20 train/dev/test; test split frozen and unseen by anyone tuning the model or rules.
- **Generation:** templates plus LLM-written variation, seeded with fake-but-valid-format identifiers produced by libraries (Faker locales `en_IN`, `hi_IN`, `de_DE`, `fr_FR`, `es_ES`, `nl_NL`) and custom generators for PAN/Aadhaar (valid checksum), IFSC, IBAN (valid mod-97), policy numbers.
- **Document types:** complaint letter, claim email, address/detail update, charge dispute, mail-thread with quoted replies, short chat-style messages, forwarded text with signatures.
- **Hard cases (mandatory share, e.g. 30%):** Hinglish; names that are also common words; names with initials and honorifics; addresses without postcodes; IDs split by spaces/hyphens/line breaks; OCR-style noise (O/0, l/1, dropped spaces); typos; numbers that look like IDs but are not (order numbers, amounts, dates); mixed scripts (Devanagari + Latin); multiple people per letter; third-party names (spouse, nominee).
- **Labelling:** spans written at generation time (character offsets, entity type, canonical value), then a human review of a sample (TARGET: 10% or 200 docs, whichever larger) to estimate label error; report the label-error rate with the results.
- **Contamination guard:** record generator seed, template ids, and the LLM used for variation; ensure no test template appears in train.
- **Release:** dataset card (how generated, entity counts per type/language, known gaps). Do not call it representative of real traffic.

## 6. Evaluation design

**Unit of scoring:** entity span with type. Report both **strict** (exact span + type) and **lenient** (any overlap, correct type); for leak risk the lenient-or-better-than-partial view matters, but also report **character-level recall** (share of sensitive characters masked) since a partly masked ID still leaks.

**Metrics, per entity type and per language, never one average:**
- Recall (primary), precision, F1 (secondary).
- Character-level recall.
- Document-level leak rate: share of documents with at least one must-mask entity not fully masked.
- False-masking rate: non-PII tokens masked (hurts LLM quality).

**Pass criteria (TARGET; agree and freeze before the test split is run):**
- Must-mask structured IDs: recall >= TBD (placeholder suggestion 99%).
- Names and addresses: recall >= TBD (placeholder suggestion 95% / 90%).
- Precision floor >= TBD overall; no must-mask type below its own floor.
- Hybrid must beat rules baseline on context entities with a confidence interval that excludes zero.
These values are placeholders; the user/DPO persona decides. Do not publish them as results.

**Statistics:** bootstrap 95% confidence intervals on every table cell; report sample counts per cell and flag cells with fewer than ~50 entities as low-confidence.

**Round-trip utility test:** on a sample (TARGET: 200 docs), run original vs redacted through the same LLM for summarise, classify intent, draft reply. Judge with a rubric (human on a subsample + LLM-judge, disclosed). Metrics: intent agreement, summary key-fact retention, restored reply exact-match of personal details, token-leak (placeholders left unrestored), hallucinated tokens.

**Robustness:** perturbation sets (typos, spacing, case, script mixing, OCR noise) to see recall drop; length stress (long threads); adversarial probes (ID split across lines, spelled-out digits) reported honestly as known misses.

**Performance:** latency per doc (p50/p95) and throughput, CPU-only and (if used) GPU; memory; model size. Measured on stated hardware.

**Privacy checks:** capture outbound traffic during a run and verify only redacted text leaves; scan outbound payloads with the rules detector plus a canary set (planted unique fake values must never appear). Report as "canary values observed outbound: N".

## 7. Workstreams and sequence (about 2-3 weeks, matches brief; confirm team size)

| Workstream | Output | Order |
|---|---|---|
| 1. Data | generators, dataset v1, label review, dataset card | week 1, starts first (blocks all) |
| 2. Rules baseline | detectors + validators + unit tests; scores on dev | week 1 |
| 3. Model arm | NER (and optional small-LLM) trained/configured; scores on dev | week 1-2 |
| 4. Hybrid + tokeniser + vault + restorer | merged pipeline, round-trip | week 2 |
| 5. Eval harness | scorer, CI, report | week 1 skeleton, week 2 finalise |
| 6. Demo + findings | UI, findings note | week 3 |

Gates: (G1) dataset v1 frozen and test split sealed; (G2) pass criteria signed off before any test-split run; (G3) one final run on the test split, results not tuned afterwards.

## 8. Deliverables

1. Recall/precision/F1 table by identifier type and language for A, B, C, with CIs and counts.
2. Leak rate and false-masking rate.
3. Round-trip utility results and token-restoration failure analysis.
4. Latency/throughput/hardware table.
5. Synthetic dataset + generator + dataset card.
6. Working in-network demo (before / during / after for one letter).
7. Findings note: what it catches, what it misses, residual risk, recommended next step.
8. Reproducible repo: pinned dependencies, seeds, one-command eval, README.

## 9. Risks and mitigations

- **Synthetic data flatters the model:** report as synthetic-only; include hard-case and perturbation sets; recommend validation on client data in a client-controlled environment.
- **Names/addresses in Indian and mixed-language text are hard:** expected main weakness; report separately, don't average away.
- **Reversible tokens remain personal data under GDPR:** state in findings; vault security is in the design, not claimed as compliance.
- **LLM drops or alters placeholders:** prompt instruction + restorer tolerance; measure failure rate.
- **Indirect identifiers:** out of scope; list as limitation.
- **Drift:** document that re-testing is needed for new formats.
- **Model licences and language coverage:** verify before choosing; record licence in the repo.
- **Eval leakage:** sealed test split and gate G3.

## 10. Suggested tech stack (candidates, to verify)

Python 3.11; FastAPI; Microsoft Presidio as framework for recognisers; spaCy and/or HF Transformers (multilingual token-classification), optionally GLiNER-type; llama.cpp/Ollama or vLLM for the small-LLM arm; Faker + custom generators; pytest; seqeval or a custom span scorer; MLflow or a simple run log for experiments; SQLite/Redis with encryption for the vault; a small React or plain HTML demo; Docker for the no-outbound-network run.

## 11. Open decisions (need answers before build)

1. Final entity list and must-mask set.
2. Languages: confirm Hindi/Hinglish plus which EU languages.
3. Pass marks per type (blank above on purpose).
4. Which external LLM for the round-trip test, and approval to send synthetic text to it.
5. Hardware available (CPU-only, which GPU?).
6. Team size and mentor assignments (five-day cycle for juniors suggests splitting the 2-3 weeks into increments).
7. Whether human-review of uncertain detections is in scope for the demo (earlier GP material pairs redaction with human review).
8. Whether the outcome is to become a published case study; if so, results fill the template only after gate G3.
