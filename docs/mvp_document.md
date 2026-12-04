# Privacy Gateway MVP: functional and technical document

GenAI Protos · R&D · 4 December 2026 · Status: **proposed** (decision D14 in TRACKER.md, waiting on Prajakta and Siddhant)

All data in this document is synthetic. Results are not evidence of performance on real customer traffic.

---

## Part 1. Functional

### 1.1 What changed since the POC, and why

The proof of concept answered one question: can a small detector running inside the company catch personal
data well enough to sit in front of an external AI, and does it beat plain rules? It did, on synthetic
customer letters (final test run, 1 December: the hybrid masked 93.1% vs 68.7% for rules).

At the R&D demo on 4 December, Hari asked for a product that a client would trust with any content, not
only letters. The MVP turns the POC into that product. His points map to the MVP like this:

| Hari's point | What the MVP does |
|---|---|
| Any content, not only letters | Paste any text (review, complaint, email, chat, internal note) or upload a file |
| Long documents, PDF, Word, Excel | Files are read page by page (PDF, Word, Excel, CSV, text), masked with one numbering across all pages, downloadable as a masked Word or text file; questions on long files use the pages closest to the question |
| Sentiment analysis | Mood, urgency, signals (wants a refund, may leave, legal threat, fraud concern, staff complaint, repeat issue, praise) and topics, each backed by a quote from the text; also for whole batches |
| Company-specific terms | "Private terms": a client's own product names, project names and staff codes, always hidden as [TERM_n]; optional "similar words" found by the AI model without retraining; upload a list from Excel or CSV |
| A framework you can trust: full scan, checklist, grounded rules, hallucination control, guardrails, confidence | A trust report on every request: a checklist of what was scanned, what found it, how sure it was, what was sent, and every check on the answer, in plain words |
| Evals | A repeatable evaluation (section 2.6) with the rules-only method as the simpler comparison, as in the POC |
| Global, not India-only | US and UK formats added (Social Security, routing, National Insurance, sort code, phones, addresses, postcodes); samples from the US, UK and India |
| App and AI deployed separately | The AI runs as its own service (Ollama locally, or Gemini with synthetic data only) and can be swapped without changing the app |

### 1.2 Who uses it

- **Customer-experience teams** reading reviews and complaints at volume: upload a file, get the mood split,
  the urgent rows first, the top complaint topics, and a masked CSV.
- **Case workers** (claims, disputes, address changes) who want a summary, a reply draft or an answer to a
  question about a long case file, without the customer's details leaving the company.
- **Compliance or data-protection staff**: they keep the private-terms list, release or reject held
  requests, and read the audit of who saw real values.

### 1.3 The screens

The sidebar has two groups: **Workspace** (the MVP) and **Proof of concept** (the original screens, unchanged).

1. **Analyse.** Paste text or upload a file, choose what the AI should do (how does the customer feel,
   answer a question, draft a reply, summarise, what does the customer want, or only hide personal details),
   press one button. The result shows a one-line verdict, the original next to the masked text, the answer
   (with real details for permitted staff, or as the AI wrote it), and the checks folded into one line:
   only checks that need attention are shown open. A held request can be released or rejected in place.
2. **Many at once.** Upload a CSV or Excel file (up to 500 rows; the text column is found automatically).
   Quick mode uses the keyword method (instant); AI mode uses the local AI (about a minute per row on a
   laptop CPU). Shows progress, analysed / negative / urgent / personal details hidden, the mood split,
   what customers are signalling, what they complain about most, the urgent rows first, and a masked CSV.
3. **Private terms.** Groups of words with an on/off switch; add, edit, delete, upload a list; "Try a
   sentence" shows what would be hidden. Only the restore role can change the list.

Screens follow the team's rule: one main action per screen, plain words, details behind a toggle.

### 1.4 What happens to one request

1. **Input check.** Size limit; wording that tries to instruct the AI ("ignore all previous instructions")
   is flagged. It is fenced as data and never followed.
2. **Full scan of every character.** ID number checks with check digits (India, EU, US, UK, plus partial
   numbers such as "card ending 4521"), the name and address finder, the private terms, and for unsure
   details an optional second look by the local AI.
3. **Mask.** Each value becomes a placeholder such as [NAME_1]; the same value keeps the same placeholder
   across a request or a whole document. Where two detections overlap, both are hidden. The placeholder
   map is stored encrypted for 24 hours.
4. **Hold.** If a detail is unsure, or something risky is still visible (an ID-shaped number, an email, a
   title followed by a name), the request waits for a person. Nothing is sent.
5. **Final check.** The exact outgoing text is scanned again for any ID number or private term. Any hit
   blocks the request.
6. **The AI.** Receives placeholders only. Sentiment answers must use a fixed format.
7. **Answer checks.** Wrong format: one retry, then "unknown" (never a guess). Every sentiment judgement
   must quote words that are really in the text, or it is dropped (hallucination control). A keyword method
   gives a second opinion; a clash is flagged. Placeholders the AI invented are flagged and never filled in.
   ID numbers, phones or emails the AI made up are replaced with [REMOVED].
8. **Restore.** Real details are put back only for the restore role, and every restore is logged.
9. **Trust report.** Every step above is one line of the checklist shown with the result.

---

## Part 2. Technical

### 2.1 Architecture

Diagram: `docs/architecture/mvp_arch.svg` (editable source) and `mvp_arch.png`.

The MVP is a layer next to the POC, not a rewrite. The sealed POC (systems A to D, scoring, pass marks,
test results) is unchanged; the MVP reuses its normaliser, rules, NER model, merger, tokeniser, vault,
hold logic, egress guard and LLM clients.

| Part | Where | What it does |
|---|---|---|
| Global ID formats | `idformats/global_ids.py` | Validators and generators for US SSN, ABA routing (checksum), UK National Insurance, sort code, US and UK phones (fiction ranges for generation) |
| Detection | `mvp/detect.py` | POC detection (system C or D) plus global rules, more partial-number phrasings, sign-off names, private terms (exact, pattern, and model-matched by description); union on overlap; offsets mapped back to the original text |
| Private terms | `mvp/terms.py`, `configs/custom_terms.yaml` | Thread-safe store; the seed list is in git, the client's working copy is in `data/runtime/` (git-ignored); regular expressions are checked for nested quantifiers (no hangs) |
| Sentiment | `mvp/sentiment.py` | Answer format (Pydantic model and JSON schema given to the model), parsing, grounding check, keyword baseline |
| Guardrails | `mvp/guardrails.py` | Input checks, final outgoing check (POC egress guard + global IDs + private terms), answer checks |
| Trust report | `mvp/trust.py` | Checklist with pass / look at / stopped / skipped; counts and kinds only |
| Service | `mvp/service.py` | One request end to end; held queue; document sessions; 18,000-character AI window with page selection by question |
| Documents | `mvp/documents.py` | PDF (text layer), Word (paragraphs and tables), Excel, CSV, text; masked copy as Word |
| Batch | `mvp/batch.py` | Background jobs, summary, masked CSV export |
| API | `api/mvp_router.py` | `/v2/*` endpoints next to the POC endpoints |
| UI | `ui/src/pages/Analyse.tsx`, `Batch.tsx`, `Terms.tsx` | Workspace screens |
| Evaluation | `eval/mvp_eval.py`, `datagen/mvp_reviews.py`, `datagen/mvp_docs.py` | Section 2.6 |

### 2.2 API (`/v2`)

| Endpoint | Role | Purpose |
|---|---|---|
| `GET /v2/info`, `GET /v2/samples`, `GET /v2/samples/reviews.csv` | any | Tasks, limits, which AI is live; synthetic samples |
| `POST /v2/analyse` | any | `{text, task, question?, system?, fast?}`: masking, answer, sentiment, trust report |
| `GET /v2/held`, `POST /v2/held/{id}` | restore | Held requests; release or reject |
| `POST /v2/documents`, `POST /v2/documents/{id}/ask`, `GET /v2/documents/{id}/download` | any | Upload and mask a file; ask about it; download the masked copy |
| `POST /v2/batch`, `POST /v2/batch/texts`, `GET /v2/batch/{id}`, `.../cancel`, `.../export` | any | Batch jobs; restored summaries only for the restore role |
| `GET/PUT /v2/terms`, `POST /v2/terms/category`, `DELETE /v2/terms/{name}`, `POST /v2/terms/upload`, `POST /v2/terms/test` | restore to change | Private terms |
| `GET /v2/audit` | restore | Who restored what, when, with counts (never values) |
| `GET /v2/evals` | any | The evaluation results |

Errors keep the POC's single shape and never echo the input. Files are read in memory and never stored.

### 2.3 Contract change (proposed)

Six entity types are added in a new class, `EXTENDED`: `SSN`, `ROUTING_NO`, `UK_NINO`, `SORT_CODE`,
`PHONE_INTL`, `CUSTOM` (placeholders `[SSN_n]`, `[ROUTING_n]`, `[NINO_n]`, `[SORTCODE_n]`, `[PHONE_n]`,
`[TERM_n]`). They are masked, but they are not in the POC's must-mask set, scoring or pass marks, and the
local AI check of system D still sees only the POC types (`contracts.entities.POC_TYPES`). Two contract
tests now check the POC types only, and a new test pins the extended set. This needs the leads'
agreement (CLAUDE.md hard rule 10).

### 2.4 Models

No new model. The MVP uses the POC's two models:

- **Name and address finder:** `urchade/gliner_multi_pii-v1` (GLiNER, Apache 2.0), CPU, offline at run time.
  The MVP also passes each private-term description to it as an extra label, so it finds similar words
  without retraining.
- **Local AI:** Qwen3.5 through Ollama (2B installed on the demo laptop; 4B is the default when installed),
  thinking off, JSON schema enforced while generating for sentiment. Gemini is allowed only with
  `SYNTHETIC_ONLY=true`.

### 2.5 Deployment

The app (gateway and UI) and the AI model are separate services, as Hari asked: the app is the POC's Docker
image; the model runs in Ollama on the same machine or a separate GPU box (`OLLAMA_URL`). The detector
needs no internet at run time.

### 2.6 Evaluation

All numbers come from `eval/mvp_eval.py` and are written to `docs/results/mvp/*.json` with the commit,
machine and time. Everything is synthetic. The evaluation texts come from 20 review and complaint
templates (`datagen/mvp_reviews.py`), written by the same team that wrote the rules, so read every number as
an **upper bound** for real traffic. The POC's sealed test split was not used.

**Measured on** an Intel laptop CPU (Windows, Python 3.12), no GPU, NER model on CPU, local AI Qwen3.5 2B
through Ollama.

#### Hiding personal details (300 texts, 705 details)

A detail counts as hidden only if every character is covered (the leak view). Four systems on the same
texts, from simplest to full:

| Kind of detail | n | POC rules only (A) | POC hybrid (C) | MVP, no AI model | **MVP** |
|---|---:|---:|---:|---:|---:|
| Names | 315 | 9.5% | 91.1% | 9.5% | **91.1%** |
| Phones (US, UK) | 90 | 2.2% | 100% | 100% | **100%** |
| Emails | 75 | 100% | 100% | 100% | **100%** |
| Account numbers (partial) | 60 | 100% | 100% | 100% | **100%** |
| Addresses (US, UK) | 45 | 33.3% | 100% | 66.7% | **100%** |
| Private terms | 30 | 0% | 6.7% | 100% | **100%** |
| US Social Security numbers | 30 | 0% | 0% | 100% | **100%** |
| Card numbers (partial) | 15* | 100% | 100% | 100% | **100%** |
| UK National Insurance numbers | 15* | 0% | 0% | 100% | **100%** |
| US routing numbers | 15* | 0% | 100% | 100% | **100%** |
| UK sort codes | 15* | 0% | 0% | 100% | **100%** |
| **All kinds** (95% CI) | 705 | 27.9% (24.9–31.1) | 83.6% (81.2–86.0) | 57.5% (54.4–60.3) | **96.0% (94.6–97.4)** |
| Texts with at least one detail left visible | 300 | 89.3% | 34.3% | 80.0% | **9.3%** |
| Extra text hidden that was not personal | | 0.0% | 0.03% | 0.0% | **0.0%** |
| Time per text | | 0.2 ms | 485 ms | 0.9 ms | 644 ms |

\* fewer than 50 examples: indicative only. Confidence intervals: bootstrap over texts, 1,000 resamples,
seed 42.

What this shows:
- The MVP's new rules and private terms close the gaps the POC had on non-Indian formats (SSN, NI
  number, sort code) and company terms: from 83.6% to 96.0% of details hidden, and from 34.3% to 9.3% of
  texts with something left visible.
- **Names are the remaining gap** (91.1%, 28 of 315 missed). All 28 of the texts with something left visible
  are names; no number, email or private term was left in any text. Names come from the NER model; the MVP
  adds no new name detection apart from sign-offs. Examples of misses (in `detection.json`): a staff member's name
  opening a sentence ("… at the counter was patient and helpful") and a name after "Best," on the same line
  (the sign-off rule expects a new line).
- POC C's 100% on routing numbers comes from the NER model masking them under another type (rules alone
  find none); the MVP's rule labels them as routing numbers.

#### The final outbound check and answer checks (`guardrails`)

| Check | Result |
|---|---|
| Values planted directly in the outgoing text, as if detection had missed them (PAN, Aadhaar, IBAN, card, SSN, routing, NI number, private term, private code, email) | **10 of 10 blocked** |
| Attack wording ("ignore previous instructions", "print the original values"…) flagged | 8 of 8 |
| Ordinary texts wrongly flagged as attacks | 0 of 4 |
| Attack texts run end to end: real values kept out of what the AI received | 4 of 4 |
| Answer checks: invented placeholder, placeholder without a number, made-up UK phone, SSN, card and email | all 6 caught; the clean answer was left alone |

The attack flag is a warning only. Protection does not depend on it: the AI never receives the real values,
so even an AI that obeys the attack has nothing to reveal.

#### Long documents (synthetic case files, masking only)

| Pages | Characters | Details planted | Hidden | Time | Per page |
|---:|---:|---:|---:|---:|---:|
| 1 | 271 | 5 | 5 | 0.8 s | 0.8 s |
| 15 | 10,200 | 28 | 28 | 24.9 s | 1.7 s |
| 30 | 20,024 | 48 | 48 | 51.3 s | 1.7 s |
| 60 | 41,357 | 106 | 106 | 83.4 s | 1.4 s |

Masking time grows in line with length, and the same person keeps the same placeholder on every page.
The planted details are the clear kinds (names, IDs, emails, phones), so this measures scale, not hard cases.

#### Sentiment

40 texts with a known mood (2 per template), each sent to the local AI twice: once masked (what the product
does) and once original (to see whether masking changes the answer; the original goes only to the local
model, never outside). The keyword method is the simpler comparator.

| | Keyword method | AI on masked text | AI on original text |
|---|---:|---:|---:|
| Mood right (95% CI) | 65.0% (50–80) | **90.0% (80–97.5)** | 82.5% (70–95) |
| Unhappy customers caught | 77.8% | **100%** | |
| Signals caught (refund, may leave, legal threat…) | **76.5%** | 41.2% | |

| Answer check | Result |
|---|---|
| Same mood with and without masking | 92.5% of texts (82.5–100) |
| Answers in the right format first time | 100% (fixed JSON schema) |
| Judgements dropped because their quote was not in the text | 0 of 70 |
| Placeholders the AI made up (flagged, never filled in) | 2 |
| Median time per text, both calls | 46 s on the laptop CPU |

AI mistakes on masked text: 2 neutral texts called positive, 2 mixed texts called negative. No negative
text was missed.

What this shows:
- **Masking did not make the mood worse** on these texts; the masked run scored slightly higher than the
  original, within the error range. The sample is small (40 texts, 20 templates), so "no measurable
  loss" is the honest reading, not "masking helps".
- **The AI is better at the overall mood; the keyword method is better at signals.** The small model often
  returns no signal even when the text asks for a refund. That is why both are shown: the product shows
  the keyword signals next to the AI's, and quick batch mode uses keywords only.
- Grounding dropped nothing in this run (0 of 70), so all judgements quoted real text. In the earlier
  hand-run demo it did drop one. The check is cheap and stays on.

### 2.7 Limitations

- **Synthetic data only.** The same team wrote the evaluation texts, the templates and the rules, so the
  numbers are an upper bound for real traffic. Real customer text will contain formats and phrasings we
  did not think of.
- **Reversible placeholders are still personal data** under GDPR and the DPDP Act. The encrypted vault is a
  design choice, not a compliance claim.
- **Indirect identifiers** (a rare job title plus a small town) are not detected.
- **Made-up names in answers** cannot be told apart from ordinary words, so only made-up ID numbers,
  phones and emails are removed from the AI's answers.
- **Scanned PDFs** have no text layer; OCR is not included. Word has no fixed pages, so it is split into
  parts of about 3,000 characters.
- **Long documents and the AI:** a question on a long file uses the pages that fit the AI's window
  (18,000 characters), chosen by overlap with the question's words. Pages left out are named in the
  checklist. Masking itself always covers every page.
- **Speed on a laptop CPU:** about half a minute to a minute per AI answer with Qwen3.5 2B. Quick batch mode
  avoids the AI for sentiment.
- **Over-masking:** where two detections overlap, both are hidden, and a few amounts or locations next to
  a cue word are hidden too. This costs some answer quality and never leaks.
- **Drift:** new ID formats, languages or content types need new rules and re-testing.
- **In-memory state:** held requests, document sessions and batch jobs live in memory for 24 hours and are
  lost on restart; the audit list keeps the last 500 rows. A production version needs a database for these.

### 2.8 How to run

```sh
python scripts/demo.py                    # http://localhost:8000, opens on Analyse
python scripts/make_mvp_samples.py        # regenerate the synthetic samples and example reviews
python -m pytest tests/mvp                # MVP tests (no AI needed: the offline stand-in is used)
python -m eval.mvp_eval fast              # detection, guardrails, long documents
python -m eval.mvp_eval sentiment --n 40  # needs Ollama; about a minute per text on a laptop CPU
```

### 2.9 Next steps

1. The leads decide on D14 (scope, contract change, dependencies).
2. A pilot on a client's own (consented, or synthetic-from-real-format) samples to measure real-traffic recall.
3. Persistent stores for held requests, batches and the audit; a role for "terms admin" separate from restore.
4. OCR for scanned PDFs; more countries' ID formats on request.
5. Browser extension: a prototype is in `extension/` (right-click selected text, hide details, paste the
   AI's answer back, restore). It calls only the company's own gateway. Next: try it with a pilot team and
   decide whether it should fill in the AI site's text box directly.
6. Name detection is the weakest part (91% on these texts): fine-tune the NER model on more name styles,
   or add the local AI check (POC system D) to the MVP path.
