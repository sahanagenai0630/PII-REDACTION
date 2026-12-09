# Dataset card: synthetic bank and insurance letters (v1.0)

Final version, 1 Dec 2026. Written by Suraj (26 Nov), checked and completed by Sahana: train and dev counts re-counted from
the files; test counts are from generation time (the sealed test file is not opened before the final run).

**Synthetic only. Not representative of real customer traffic.** Every name, address and identifier is
made up. IDs are generated to pass their checksums (so the detectors are tested on realistic shapes) but
belong to nobody.

**In short.** We couldn't use real customer letters, so we wrote a generator that produces realistic
ones: complaints, claim emails, card disputes and chat messages, in six languages, each with the exact
position of every personal detail recorded as it is written. Some letters are deliberately awkward (IDs
broken across lines, scanning errors, names that are also ordinary words) because real letters are. The
letters used for the final test are written in different wording, so they test whether the filter copes
with something it hasn't seen.

## Summary

| | |
|---|---|
| Letters | 2,000 (train 1,212 · dev 396 · test 392) |
| Languages | English, Hindi (Devanagari), Hinglish (romanised Hindi), German, French, Spanish |
| Document types | complaint, claim email, detail update, charge dispute, mail thread with quoted reply, chat message, forwarded mail with signature |
| Identifier types | 18 (below), 12,360 labelled values |
| Hard-case letters | 702 (35%) generated in hard mode (tag `hard`). Hard-case features such as honorifics and third parties also occur in ordinary letters: 1,136 of the 1,608 train and dev letters carry at least one hard-case tag |
| Generator | `datagen/generate.py`, version 1.0, seed 42 (`make data`) |
| Files | `data/splits/{train,dev,test}.jsonl`; one letter per line, format in [contracts.md](contracts.md) §3 |
| Test hash | `data/splits/test.sha256` → `efe84a67e9d55c4dc90d1514635ae0393bf9d4675ddbbb8149115c9f3736a4e2` |

## Intended use

- Measuring recall and precision of the detection systems in this POC (rules, model, hybrid), by
  identifier type and by language.
- Tuning thresholds, cue lists and model choice on the **dev** split only.

Not intended for: training production systems, claims about performance on real customer traffic, or any
use that treats these letters as real.

## How it was made

1. Each letter picks a language, a document type and whether it is a hard case.
2. Its sentences are drawn from per-language sentence pools: greeting, introduction, ID sentences, the
   issue, third parties, contact details, closing and signature, quoted reply or forwarded header.
3. Slots such as `{NAME}` and `{PAN}` are filled with values, and their character offsets are recorded at
   that moment, so the labels are exact by construction. Every record is checked with
   `text[start:end] == value`.
4. Values come from:
   - **Faker** names and addresses per locale (`en_IN`, `hi_IN`, `de_DE`, `fr_FR`, `es_ES`);
   - checksum-valid IDs from `idformats/`: PAN, Aadhaar (Verhoeff), card (Luhn), IBAN (mod-97),
     DE tax ID (ISO 7064), FR NIR (key 97), ES DNI/NIE (mod-23);
   - invented account, policy and claim formats, documented in `idformats/internal.py`.
5. **Decoys** that are not personal data and are never labelled: amounts, dates, order numbers, ticket
   numbers, and 12-digit transaction IDs shaped like Aadhaar.

### Split: template-level, sealed test

Train and dev letters use the main sentence pools in `datagen/templates.py`. These are the only ones used
to write and tune the rules and the merge logic. **Test letters use only** `datagen/templates_test.py`:
the same slots in different wording (for example "Customer name: X", "last four digits", "Endziffern",
key-value lines, other closings). This measures how detectors handle phrasing they were not built for.
The test split is scored once, after the pass marks and thresholds are frozen (gate G3). An early run on
26 Nov, made before that freeze, was set aside with the leads and archived in `docs/results/archive/`; the
team saw its numbers, so the final run is not fully blind (every change since was tuned on dev only).

## Counts per identifier type

| Type | Train | Dev | Test |
|---|---|---|---|
| NAME | 2,530 | 823 | 841 |
| ADDRESS | 509 | 177 | 149 |
| DOB | 312 | 91 | 115 |
| PAN | 278 | 89 | 62 |
| AADHAAR | 240 | 61 | 60 |
| IFSC | 112 | 43 | 42 |
| UPI | 107 | 35 | 40 |
| PHONE_IN | 371 | 120 | 139 |
| IBAN | 311 | 96 | 91 |
| DE_TAXID | 80 | 21 | 15 |
| FR_NIR | 65 | 29 | 26 |
| ES_DNI | 102 | 34 | 19 |
| PHONE_EU | 375 | 128 | 108 |
| CARD | 382 | 123 | 141 |
| EMAIL | 426 | 144 | 138 |
| ACCOUNT_NO | 572 | 194 | 218 |
| POLICY_NO | 481 | 166 | 68 |
| CLAIM_NO | 281 | 101 | 79 |

## Letters per language

| Language | Train | Dev | Test |
|---|---|---|---|
| English (`en`) | 281 | 81 | 116 |
| Hindi (`hi`) | 172 | 52 | 60 |
| Hinglish (`hi-Latn`) | 226 | 80 | 59 |
| German (`de`) | 196 | 64 | 47 |
| French (`fr`) | 169 | 58 | 54 |
| Spanish (`es`) | 168 | 61 | 56 |

## Hard cases

Tagged in each record's `hard_case_tags`: `split_id` (Aadhaar, phone or IBAN split by spaces, hyphens or
line breaks), `ocr_noise` (`O`/`0`, `l`/`1`, `S`/`5`, `B`/`8` inside a PAN), `lowercase_id`, `initials`,
`honorific`, `third_party` (spouse, nominee, relative), `common_word_name` (Prem, Sagar, Asha, Rose, Hope
…), `address_no_postcode`, `mixed_script` (Latin names in a Hindi letter) and `decoy_number`.

## Known gaps

- **No LLM paraphrasing.** Wording comes from hand-written templates. Real letters are more varied, longer
  and messier. The planned Gemini paraphrase step was not run.
- **Human label review pending.** Labels are exact by construction, but the 200-letter hand check (below)
  has not been done yet. Some sentence joins are awkward.
- **Hindi is written by a non-native template author** and has a small vocabulary. Faker's `hi_IN`
  addresses are partly odd.
- Thin cells: DE_TAXID, FR_NIR, ES_DNI, IFSC and UPI each have fewer than 50 test entities.
- **Not covered:** GSTIN, voter ID, passport, driving licence, VAT ID, spelled-out digits, scanned images,
  very long threads, and adversarial text.
- **No multi-letter groups.** The plan asked for 100 groups of letters sharing one prompt (`group_id`), to
  test that `[NAME_1]` can never mean two people. None were generated. The case is covered by code tests
  (placeholders never cross requests; one numbering per `group_id`) and by a robustness run that joins six
  letters into one thread, but not by labelled data.
- About 3% of letters are flagged `canary` in `meta` (28 in train, 17 in dev). The privacy run goes further
  and treats **every** personal value in a letter as a canary when scanning what would be sent.
- Messy and hostile variants (lowercase, typos, split IDs, OCR noise, look-alike letters, zero-width
  characters, spelled-out digits) are not stored in the dataset; the two robustness tools generate them
  from dev letters at evaluation time (`eval/robustness.py`, `eval/robustness_adversarial.py`).

## Label quality

Sahana hand-checks 200 letters sampled from train and dev (stratified by language, fixed seed). The test
split is never sampled.

```
python -m eval.label_review sample --splits train,dev --n 200
python -m eval.label_review score --csv data/scratch/label_review/review.csv
```

Label error rate = (wrong type + wrong span + not personal data + missed) / (labels reviewed + missed),
with a 95% bootstrap interval over letters.

**Result (1 Dec): label error rate 1.5%** (95% interval 0.9% to 2.2%, resampling letters). 1,262 labels in
200 train and dev letters were checked: 1,243 correct, 19 with the wrong span, 0 with the wrong type, 0 labelled
that are not personal data, and **0 personal details missed**.

**How it was checked.** The plan was a hand check by Sahana. At her request, the 200 letters were reviewed by
Claude (an AI assistant) instead, in four batches, each against the same written rules from the project brief
(what counts as personal data, span conventions, decoys). Every label's offsets were also checked by script.
Sahana spot-checks 20 of the letters by hand (`data/scratch/label_review/spotcheck_20.md`); until then, read
this as an AI review, not a human one.

**All 19 errors are one convention.** Partial account numbers written with a mask, such as "a/c XX4521", are
labelled over the digits only (`4521`); the brief says the label should include the mask characters
(`XX4521`). A script confirms this holds for all 140 such values in train and dev, and the test split was made
by the same generator. It leaks nothing (the `XX` is not personal data), but it does affect exact-span scores:
the hybrid masks `XX4521` as the brief asks, so on dev all 28 of these count as boundary misses. That alone
explains why "other structured" IDs score 96.9% on exact spans (mark: 97%) while every character of them is
masked. The data is not changed (frozen at G1, test hash committed); the convention is recorded here and in the
decision log.

**Generated-data leak check** (`eval/data_check.py`): the rules found **0** checksum-valid IDs in train and
dev that are not in the labels, so no unlabelled personal data was introduced by generation.

## Limitations that apply to every result on this data

- **All data is synthetic.** Results on it are not evidence of performance on real traffic.
- **Indirect identifiers are out of scope.** A rare job title plus a small town can identify someone
  without any labelled detail. These are not labelled or measured.
- **Drift.** New ID formats, new letter types or new languages need re-testing. Results hold only for the
  formats generated here.
- ACCOUNT_NO, POLICY_NO and CLAIM_NO use formats we invented (`idformats/internal.py`). Real
  institutions' formats differ.

## Reproducibility

The committed files in `data/splits/` are the dataset of record. Re-running the generator today does
**not** rebuild them byte for byte: the generator was changed after the files were written (checked 26 Nov
by comparing hashes, without opening the test split). So:

- never regenerate in place: `datagen/generate.py` refuses to overwrite an existing `test.jsonl`;
- `data/splits/*.jsonl` are stored with LF line endings on every OS (`.gitattributes`), so the test file
  always matches `data/splits/test.sha256`, including on Windows.

### Known label defect

5 of the 101 German tax IDs in train and dev have one digit three times in a row, which the official
IdNr rules forbid (ELSTER, Stand 02.09.2026). They pass the ISO 7064 check digit. The rules detector
masks them as shape-only (`validated: false`), so they still count as caught.

## Licence and provenance

Generated by this project's code. Fake values come from Faker (MIT licence) and our own generators. No
LLM was used to write or paraphrase the letters. Licences of all dependencies are in `THIRD_PARTY_LICENSES.md`.
