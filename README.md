# Privacy Gateway: redact personal data before it reaches an LLM

A proof of concept (POC) by GenAI Protos for banks and insurers, built on **synthetic data only**.

A privacy filter runs **inside the bank's network**. Before a customer letter goes to a large language
model, the filter finds the personal data (names, addresses, dates of birth, PAN, Aadhaar, IBANs, account,
card and phone numbers and more) and swaps each value for a placeholder. Only the placeholder text is sent
to the LLM. When the reply comes back, the real values are put back in, for people allowed to see them.

```
Customer letter:  Dear Sir, I am Rajesh Kumar, PAN AKRPK4821M, call me on +91 98450 12763.
Sent to the LLM:  Dear Sir, I am [NAME_1], PAN [PAN_1], call me on [PHONE_1].
LLM reply:        Dear [NAME_1], we will call you on [PHONE_1] today.
Restored reply:   Dear Rajesh Kumar, we will call you on +91 98450 12763 today.
```

**The question this POC answers:** can a small detector running locally catch personal data well enough
to sit in front of an external LLM, and does it beat plain rules?

Missing one Aadhaar number is a leak, while masking an order number by mistake only makes the answer
slightly worse. So **recall** (how much personal data gets masked) is the main measure, and precision is a
floor that must not drop too low. Every number below is broken down by identifier type and language in
the full reports.

**Start here**

| To see | Open |
|---|---|
| The product in 2.5 minutes | `docs/demo/privacy_gateway_product.mp4` |
| The MVP story and results | [Case study](docs/mvp_case_study.pdf) · [Functional and technical document](docs/mvp_document.pdf) · [MVP report](docs/mvp_report_raw.pdf) · [Blog](docs/mvp_blog.pdf) |
| The POC answer and final test results | [Project document](docs/project_document.md) · [Findings summary](docs/findings_summary.md) |
| The engine as a component for other apps | [PACKAGE.md](PACKAGE.md) |
| Running it | [Quick start](#quick-start) · [Deployment](docs/deployment.md) · [Browser extension](extension/README.md) |

---

## Contents

0. [After the demo: the MVP workspace](#after-the-demo-the-mvp-workspace)
1. [Status at a glance](#status-at-a-glance)
2. [Results](#results)
3. [How it works](#how-it-works)
4. [The product](#the-product)
5. [Quick start](#quick-start)
6. [Running the evaluation](#running-the-evaluation)
7. [Safety rules and how they are enforced](#safety-rules-and-how-they-are-enforced)
8. [API](#api)
9. [Configuration](#configuration)
10. [Tests and quality checks](#tests-and-quality-checks)
11. [Dataset](#dataset)
12. [Repository layout](#repository-layout)
13. [Limitations and known issues](#limitations-and-known-issues)
14. [Team and further documents](#team-and-further-documents)

---

## After the demo: the MVP workspace

After the POC demo, the feedback was: any kind of content, not only bank letters; sentiment analysis;
PDF, Word and Excel files and long documents; a company's own private terms; examples from outside India;
and a clear trust story (checks, grounding, guardrails, confidence, evals). The MVP adds this as a new
layer (`mvp/`, API under `/v2`), and the UI is one product for both. The POC systems, the sealed test split
and the frozen pass marks are unchanged.

| Feedback | What was built |
|---|---|
| Any content | One **Protect** page for any text or file: letters, reviews, complaints, emails, chats, notes |
| Sentiment | Mood, aspects and signals (refund, may leave, legal threat…), each with a quote from the text. Judgements whose quote is not in the text are dropped. A keyword method runs alongside as a second opinion |
| Files and long documents | PDF, Word, Excel, CSV and text, masked page by page with the same placeholders across pages |
| Your company's words | Type a word or upload a spreadsheet (no code changes); exact words, patterns (e.g. `EMP-######`) and "words like" descriptions, kept on the server |
| Global examples | US SSN and routing numbers, UK National Insurance numbers and sort codes, US and UK phones |
| Trust framework | A plain checklist on every answer: what was looked for, the final outbound check, answer checks (made-up placeholders or ID numbers are removed), confidence and what was held |
| Spreadsheets of reviews | Drop a CSV or Excel file on Protect and choose "Read every row": mood, urgent rows and topics in one view, results as CSV |
| Evals | `python -m eval.mvp_eval fast`, shown on the **Results** page (tab "Any content") |
| Follow-up questions | Keep asking about the same text or document, with the same placeholders and the earlier turns (placeholders only) |
| Browser extension | `extension/` for Chrome and Edge: details hidden the moment you press Send in ChatGPT, Gemini, Copilot and Claude, or any chat site after one tap on "Protect this site", files and whole pages from the popup, right-click menus on any page; one numbering per chat, so [NAME_1] is the same person in every message and one answer goes back in one go; downloadable from the app |

**Measured (synthetic texts written by us; read as an upper bound):**

| Measure | Simpler comparator | MVP |
|---|---:|---:|
| Personal details hidden (705 details, 300 texts) | POC rules 27.9%, POC hybrid 83.6% | **96.0%** (CI 94.6–97.4) |
| Texts with something left visible | POC hybrid 34.3% | **9.3%** (all of them names) |
| Planted values stopped by the final outbound check | | **10 of 10** |
| Long documents: details hidden at 1, 15, 30, 60 pages | | **all**, about 1.5 s a page |
| Mood right (40 texts, local Qwen3.5 2B) | keyword method 65.0% | **90.0%** |
| Same mood with and without masking | | 92.5% |
| Signals caught (refund, may leave…) | keyword method **76.5%** | AI 41.2% (so keywords stay on) |

Names are the weakest kind of detail (91.1%). Every number is in `docs/results/mvp/`.

Full write-up (functional and technical): [docs/mvp_document.md](docs/mvp_document.md). Case study with screenshots:
[docs/mvp_case_study.md](docs/mvp_case_study.md). Blog, how we use the models: [docs/mvp_blog.md](docs/mvp_blog.md).
Screenshots of every feature: [docs/mvp/screens/](docs/mvp/screens/). Product film (152 s, music, no voice-over):
`docs/demo/privacy_gateway_product.mp4`. Extension: [extension/README.md](extension/README.md).
The new ID types need the leads' agreement before they become part of the shared contract (decision D14,
proposed).

---

## Status at a glance

| Part | State |
|---|---|
| Four detection systems: **A** rules, **B** model, **C** hybrid, **D** hybrid + local LLM check | Built, evaluated on dev and on the sealed test split |
| Placeholders, encrypted vault, restore with "invented" and "ambiguous" flags | Built |
| Outbound check that blocks any identifier still visible | Built |
| Hold for human review, review queue with audit | Built |
| Restore role, restore audit, logs that never carry values | Built |
| Product UI (live redaction, review queue, results, how it works) | Built |
| Privacy run, review-layer curve, generated-data leak check | Built, run on dev |
| Single final run on the sealed test split | Done 1 Dec, A to D, after the leads' sign-off (see [Final test result](#final-test-result)) |
| Docker deployment with the AI parts on a network without internet; no-egress and vault security tests | Built, smoke-tested (12 of 12) |
| Round-trip answer-quality study | Run on 40 dev letters with automatic scoring |
| Product film (90 s, music, no voice-over) | `docs/demo/privacy_gateway_demo.mp4`, rebuilt with `scripts/demo_video/film/` |
| Roadmap: Postgres vault with managed keys, small-LLM-only system (B-LLM), human-scored answer study | Planned next steps |

---

## Results

All results below are on the **dev split**: 396 synthetic letters in six languages, CPU only (Intel
i7-8665U, 8 threads, no GPU). Each number has a 95% confidence interval in
[`docs/results/dev/report.md`](docs/results/dev/report.md).

> **Read these as an upper bound.** The dev letters share sentence templates with the letters the rules
> were written against. Letters in new wording are in the sealed test split. See
> [About the test split](#about-the-test-split).

### Headline numbers

| | A · Rules | B · Model | C · Hybrid | D · Hybrid + LLM check |
|---|---|---|---|---|
| **Personal details masked** | 99.1% | 89.8% | **99.8%** | **99.8%** |
| Names masked | 97.7% | 91.7% | **99.8%** | **99.8%** |
| Addresses masked | 98.3% | 66.7% | 98.3% | 98.3% |
| Precision (masks on real personal details) | 100.0% | 94.5% | **98.3%** | **98.4%** |
| Letters with at least one detail not fully masked | 4.8% | 33.6% | **1.3%** | **1.3%** |
| Time per letter (CPU, median; slowest 5% in brackets) | 1 ms | 1.0 s (1.7 s) | 0.9 s (1.6 s) | 1.1 s (2.0 s) |

All four columns: 1 Dec, on the final detection (see [Robustness](#robustness)). Speed: dedicated
measurement on an idle laptop (`docs/results/dev/speed.md`); laptop timings vary by about a third
between runs, and D's slowest letters depend on how many details it has to check (25 letters timed).

### What would actually have left the network

The **privacy run** sends every dev letter through the real redacted path: the real tokeniser, the real
hold logic, the real outgoing prompt and the real outbound check. A held letter or a blocked prompt never
leaves. Every personal value in a letter is treated as a canary and searched for in what would be sent.

| | A · Rules | B · Model | C · Hybrid | D · Hybrid + LLM check |
|---|---|---|---|---|
| **Personal values observed outbound** | 15 (names) | 29 | **0** | **0** |
| Values left partly visible (for example a city with the street masked) | 5 | 8 | 2 | 4 |
| Letters held for a human | 40% | 60% | 43% | **35%** |

Source: [`docs/results/dev/privacy_run.md`](docs/results/dev/privacy_run.md).

### Does the hybrid beat plain rules?

Paired bootstrap, 1,000 resamples of letters, 95% interval:

| Comparison | Names, exact spans | Names, characters covered | Addresses |
|---|---|---|---|
| C − A | **+1.7 points** (0.6 to 2.9) | **+2.1 points** (1.1 to 3.2) | no clear difference |
| D − A | **+1.7 points** (0.6 to 2.9) | **+2.1 points** (1.1 to 3.2) | no clear difference |

So the hybrid beats rules on names, with an interval that excludes zero. On addresses it does not.

### What the local LLM check (D) adds

D catches nothing that C misses: on dev both hide the same details and both send 0 values out. (In the
26 Nov count, D sent 118 uncertain spans to the local Qwen model, confirmed 117, unmasked 1 and failed on
none.) Its value is **review workload**: because confirmed spans are no longer "uncertain", D holds 35% of
letters for a human instead of 43% for C, at the cost of the local model's time on CPU.

### Robustness

Two runs on dev letters, both on the final combined detection. Share of the changed details still fully masked.

**Messier letters** (`eval/robustness.py`, 150 letters, rules vs hybrid):

| Change to the letter | A · Rules | C · Hybrid |
|---|---|---|
| Whole letter in lowercase | 63.4% | **98.2%** |
| Typos outside personal details | 94.4% | **99.0%** |
| IDs split by a space or a line break | 8.2% | **90.9%** |
| OCR noise in IDs (O for 0, l for 1) | 26.0% | **88.7%** |
| Devanagari digits | 100% | **100%** |
| Phone numbers spelled out in words | 0.0% | 11.3% |
| Six letters joined into one long thread | 99.1% | **99.8%** |

**IDs written in hostile ways** (`eval/robustness_adversarial.py`, 120 letters, 421 IDs per row):

| How the IDs were written | A · Rules | B · Model | C · Hybrid |
|---|---|---|---|
| Unchanged | 100% | 91.2% | **100%** |
| Zero-width characters, full-width or Devanagari digits | 100% | 91.2% | **100%** |
| Extra hyphens | 23.8% | **92.2%** | 89.8% |
| Split over two lines | 2.6% | **90.3%** | 85.7% |
| Lowercase | 67.9% | 91.7% | **97.6%** |
| Cyrillic look-alike letters | 24.5% | **92.4%** | 86.7% |

Rules alone break on formatting they were not written for. The final hybrid combines two fixes:
- **keep the whole ID** (Suraj, 29 Nov): when a rule matches only part of an ID, the hybrid takes the
  union with the model's span, and keeps the model's ID guesses down to the model's own threshold (0.35).
  Before this, split IDs in the hybrid were masked only 60.7% of the time;
- **an ID must look like one** (Sahana, 30 Nov): a model guess typed PAN, Aadhaar, card, IBAN or IFSC must
  have that ID's shape. It was first dropped because it lost disguised IDs; it is back, now ignoring
  spaces, hyphens and OCR or Cyrillic look-alike characters. It stops the model masking ticket and order
  numbers as "PAN": precision 98.3% instead of 96.8% without it.

The cost shows in the last table: when the model gives a real ID the wrong type, the shape check drops
its span, so on hyphenated, line-split and look-alike IDs the hybrid stays a few points below the model
alone (without the check it reached 93.8%, 89.8% and 93.6%). Spelled-out phone numbers are a known miss.

### Where the next gains are

- **Hindi in Devanagari**: 9.6% of Hindi letters still have a detail not fully masked under C and D (all
  other languages: 0%). The model alone finds only 34% of Hindi names.
- **Held share**: a third or more of letters are held for review, mostly because the synthetic letters
  contain deliberate look-alike numbers (order and transaction numbers shaped like Aadhaar). The real
  mix of such numbers is unknown.

### Final test result

The test split (392 letters, 2,351 personal details) uses sentence templates the rules were never written
against. It was scored **once**, on 1 Dec, after the leads signed off the pass marks (commit `02d43ea`,
`docs/results/test/RUN_INFO.json`). Nothing was tuned afterwards. **This is the fair result.**

| | A · Rules | B · Model | C · Hybrid | D · Hybrid + LLM check |
|---|---|---|---|---|
| Personal details masked | 68.7% | 87.9% | **93.1%** | **93.1%** |
| Names masked | 35.3% | 88.9% | **89.9%** | 89.8% |
| Letters with a detail not fully masked (before review) | 83.7% | 38.8% | **25.3%** | **25.3%** |
| Precision (overlap) | 98.0% | 94.5% | 96.1% | 96.2% |
| Letters held for a human | 42% | 63% | 45% | 33% |
| **Personal values that would have reached the LLM** | 413 | **31** | 51 | 65 |

- **Pass marks (signed off: character recall, overlap precision), hybrid C:** met for other structured
  IDs (97.5%), DOB (100%) and addresses (96.5%); **missed** for checksum IDs (98.8% vs 99%) and names (90.7%
  vs 92%). Every precision floor is met. C beats A on names (+54 points) and addresses (+6 points), with
  intervals that exclude zero.
- **Where the leaks come from:** partial account and card numbers in phrasings the rules don't know ("the
  card that ends with", "last 4 digit", "acabada en", "finissant par", "अंतिम अंक"), and Hindi names in
  Devanagari (65 of 82 missed names). Hindi letters: 87% with a detail showing; Hinglish 34%; the other
  languages 6% to 12%.
- **D does not help on unseen wording:** it holds fewer letters, so more leaks go out (65 vs 51).
- **Counting note:** the privacy run's first count searches the outgoing prompt for each value and
  over-counts (C: 60). The table uses the careful count, character by character per value occurrence.

An earlier test-split run (26 Nov, older code, before the freeze) was set aside with the leads and is
archived in [`docs/results/archive/`](docs/results/archive/test_2026-11-26_set_aside.md). Because the team
saw those numbers, this run is not fully blind; every change in between was tuned on the dev split only.

---

## How it works

![Architecture of the Privacy Gateway](docs/architecture/arch.svg)

**In one sentence:** personal details are swapped for placeholders inside the network, anything uncertain
waits for a person, the outgoing text is checked once more, the LLM only ever sees placeholders, and the
real values are put back afterwards for people allowed to see them.


| Step | What it does | Code |
|---|---|---|
| Normalise | Unicode NFKC, removes zero-width characters, turns digits from any script (Devanagari ७३९४, full-width) into 0-9, and keeps an exact offset map back to the original | `privacy_gateway/engine/normalise.py` |
| **A · Rules** | Patterns plus checksums (Verhoeff, Luhn, IBAN mod-97, ISO 7064, NIR key, DNI mod-23) plus cue words in six languages. An ID that fails its checksum is still masked when its shape is distinctive or a cue word is near | `privacy_gateway/engine/rules.py` |
| **B · Model** | [GLiNER multi-PII](https://huggingface.co/urchade/gliner_multi_pii-v1) (mDeBERTa-v3 backbone, about 300M parameters, Apache-2.0), CPU only, offline, long letters split into chunks | `privacy_gateway/engine/model.py` |
| **C · Hybrid** | Rules for structured IDs, the model for names, addresses and dates of birth, merged by priority and length | `privacy_gateway/engine/detect.py` |
| **D · Hybrid + LLM check** | C, then model spans scored 0.50-0.85 go to a local Qwen3.5 model (Ollama) with 200 characters of context, thinking off, a fixed JSON schema. It can only unmask. A timeout, invalid JSON or unknown type keeps the mask | `privacy_gateway/engine/escalate.py` |
| Placeholders | `[NAME_1]`, `[PAN_1]`, `[ACCT_1]`, `[PHONE_1]` … The same value gets the same placeholder. Placeholder-like text already in the letter is never reused | `privacy_gateway/engine/tokenise.py` |
| Vault | Placeholder map per request, AES-256-GCM encrypted and bound to its request id, 24 h expiry, never logged. `make demo` keeps it in an owner-only SQLite file (`data/vault/vault.db`, key in `.env.secrets`) so it survives restarts | `privacy_gateway/engine/vault.py` |
| Hold | Holds a letter for a human if a model span is uncertain, something personal-looking is still visible after redaction, a Hinglish name was found with low confidence, or an ID-shaped number fails its checksum with no cue | `privacy_gateway/engine/hold.py` |
| Outbound check | Re-scans the exact outgoing prompt; any identifier still visible blocks the call | `privacy_gateway/engine/llm.py` |
| LLM | Local first: Ollama Qwen3.5, then llama.cpp, then an offline stub. Gemini only on request and only with `SYNTHETIC_ONLY=true` | `privacy_gateway/engine/llm.py` |
| Restore | Puts values back for the restore role only, with an audit row. Accepts `[NAME_1]`, `NAME_1`, `[name 1]`, `[ NAME-1 ]`. Placeholders the model invented (`[DATE_1]`) or without a number (`[NAME]`) are flagged, never guessed | `privacy_gateway/engine/tokenise.py`, `api/` |
| Gateway | Contract endpoints, roles, restore and review audit, one error format that never echoes the input, logging through an allow-list | `api/` |

**Identifiers covered (18 types).** Name, address, date of birth. India: PAN, Aadhaar, IFSC, UPI ID,
mobile. EU: IBAN, German tax ID, French social security number (NIR), Spanish DNI/NIE, phone. Both: card
number, email, account number (including partial ones such as "account ending 4521"), policy number,
claim number.

**Languages.** English, Hindi (Devanagari), Hinglish (romanised Hindi), German, French, Spanish. Hindi
and Hinglish are always reported as separate rows.

---

## The product

The gateway serves a React UI on <http://localhost:8000>. There is no header bar or sidebar: the logo sits
quietly at the top left, and a floating dock at the bottom centre holds Protect, To check (with a count),
Your words and Results, then How it works and Extension, and a status dot. The screens are described in [docs/mvp_document.md](docs/mvp_document.md).

- **Protect.** One box: paste text or drop a file (PDF, Word, Excel, CSV, text). The personal details light
  up by themselves, with a line such as "6 personal details hidden: 2 names · 1 card · 1 phone". Then one tap
  on a filter-style chip under "Ask the AI to" (draft a reply, summarise, how do they feel, what do they
  want, ask a question); the likely choice is marked. A three-stop tracker follows the work, and the answer comes back
  with the real details in place and a Copy button. Under it, ask follow-up questions like a chat ("make it
  shorter", "who is Tyler?"): each question is hidden with the same placeholders, the AI sees the earlier turns
  with placeholders only (`POST /v2/followup/{request_id}`), and every answer comes back with the real details.
  "How it was protected" opens what the AI saw, the checks and the list of hidden details. The page starts
  empty; every example, including a 40-review spreadsheet, is in the "Try an example" list inside the box.
  A spreadsheet adds "Read every row".
- **To check.** Anything unclear waits here with its reason in one line. Coloured words will be hidden:
  select a missed word to hide it too, click a coloured one to show it. Then **Looks good, send it** or
  **Don't send**. A final check still runs.
- **Your words.** Type a word and press Enter, or upload a spreadsheet; try a sentence and see your words
  marked as you type.
- **Results.** The answer to the POC question and four key numbers first; **See all the numbers** opens
  the comparison, the practice letters, speed, messier letters and the breakdown. A second tab covers any
  content (worldwide formats, company words, mood, long documents).
- **How it works.** One letter step by step, where it can run and what is good to know; the safety checks
  and the four methods are under **More detail**.
- **Get the extension.** What it does, a download, and three install steps.

The demo signs in as a user allowed to see real values. The permission rule is enforced by the gateway:
without the restore role, real values are never returned, and every restore is logged.

---

## Quick start

### With Docker (recommended)

```sh
git clone -b suraj git@github.com:sahanagenai0630/PII-REDACTION.git
cd PII-REDACTION
make deploy-setup     # once: vault key in .env.secrets, build the image, pull the local LLM (~17 GB disk)
make deploy           # proxy + gateway + ollama; open http://localhost:8000
make deploy-test      # 12-check smoke test
```

The gateway and the LLM run on an internal Docker network with no internet access; only the proxy is
published, on 127.0.0.1. Details, backups and troubleshooting: [`docs/deployment.md`](docs/deployment.md).
Handover summary for the leads: [`docs/handover.md`](docs/handover.md).

### From source

**You need:** Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), Node 20+ (for the UI), about 3 GB of
disk, and [Ollama](https://ollama.com) for the LLM step. Without Ollama the demo uses an offline stub and
says so.

```sh
git clone https://github.com/sahanagenai0630/PII-REDACTION.git
cd PII-REDACTION
uv sync --locked --all-groups          # Python dependencies (CPU-only PyTorch)
uv run python -c "from gliner import GLiNER; GLiNER.from_pretrained('urchade/gliner_multi_pii-v1')"
                                       # the detector model, once (about 1.1 GB); afterwards it runs offline
ollama pull qwen3.5:4b                 # the local LLM, once; on small CPUs qwen3.5:2b also works
uv run python scripts/demo.py          # builds the UI on first run, then serves http://localhost:8000
```

With `make` (Linux, macOS, or Windows with make installed) the same steps are `make setup`, `make model`
and `make demo`.

`scripts/demo.py` starts the gateway on the real pipeline with `DEMO_MODE=true`. It generates new keys for
the two demo roles at every start and hands them to the page only on localhost.

---

## Running the evaluation

| Command | What it does | Output |
|---|---|---|
| `uv run python -m evaluation.run --split dev --systems ABCD` | Scores the four systems (about 35 min on CPU, mostly system D) and saves every prediction | `docs/results/dev_results.*`, `runs/dev/{A,B,C,D}.jsonl` |
| `make report SPLIT=dev` | Full report: strict, lenient and character recall, precision, 95% intervals, pass-mark groups, C − A and D − A | `docs/results/dev/report.*` |
| `make review-curve SPLIT=dev` | Share of letters held versus leaks a reviewer would catch, at several thresholds | `docs/results/dev/review_curve_*` |
| `uv run python -m eval.privacy_run --split dev` | What would leave the network on the redacted path | `docs/results/dev/privacy_run.*` |
| `uv run python -m eval.robustness --split dev` | Messier letters: lowercase, typos, split IDs, OCR noise, Devanagari digits, spelled-out digits, long threads (rules vs hybrid, about 12 min) | `docs/results/dev/robustness.*` |
| `uv run python -m eval.robustness_adversarial --split dev` | IDs written in hostile ways: zero-width characters, full-width digits, extra hyphens, line breaks, look-alike letters (A, B, C, about 10 min) | `docs/results/dev/robustness_adversarial.*` |
| `uv run pytest tests/security` | Security tests: vault at rest, no network egress, raw letters refused by every LLM provider | printed |
| `uv run python -m eval.data_check --splits train,dev` | Checksum-valid IDs in a letter that are not labelled (currently 0 of 1,608 letters) | printed |
| `uv run python -m eval.label_review sample --splits train,dev --n 200` | Sample sheet for the human label review | `data/scratch/label_review/` |

Every evaluation command refuses the test split unless `ALLOW_TEST_SPLIT=G3` is set **and** gate G2 is
marked passed in `TRACKER.md`. The dataset generator refuses to overwrite `data/splits/test.jsonl`.

**Metrics.** Never one average: everything is per identifier type and per language.

| Metric | Meaning |
|---|---|
| Details masked (primary) | the value is fully covered by masks of any type, so it did not leak |
| Strict recall | same start, end and type |
| Lenient recall | overlaps a mask of the same type |
| Character recall | share of the value's characters covered by any mask |
| Precision | share of masks that overlap a real personal detail |
| Letters with a leak | letters with at least one must-mask detail not fully covered |
| False masking | masked characters outside every personal detail |

Intervals: bootstrap over letters, 1,000 resamples, fixed seed. Rows with fewer than 50 examples are
marked low confidence.

---

## Safety rules and how they are enforced

| Rule | How the code enforces it |
|---|---|
| No real personal data | All letters come from the generator; IDs are synthetic but checksum-valid. `eval/data_check.py` looks for unlabelled IDs |
| The test split stays sealed until the final run | One guard (`eval/guard.py`) used by every loader; the generator will not overwrite it; its SHA-256 is committed |
| Logs never carry values | `api/safe_log.py` keeps only allow-listed fields (ids, types, counts, timings); a test checks that no letter value reaches the logs |
| Fail closed | Checksum failures with a distinctive shape stay masked; D keeps the mask on any LLM failure; uncertain letters are held |
| Only placeholders leave | The outbound check re-scans the exact prompt and blocks on any identifier, including shape-only ones |
| Gemini only with synthetic data | Refused unless `SYNTHETIC_ONLY=true` |
| Restore is privileged | Restore role only (403 otherwise); every restore and review action writes an audit row without values |
| Nothing leaves the machine but the prompt | A test traps every socket during the whole redacted path and allows loopback only (`tests/security/test_no_egress.py`) |
| Real values encrypted at rest | AES-256-GCM per request, request id as associated data, owner-only file, expiry; no key means no start (`tests/security/test_vault_at_rest.py`) |

The full threat model, with each threat, its control and the test that proves it, is in
[`docs/security.md`](docs/security.md).

---

## API

Interactive docs at <http://localhost:8000/docs>. Callers send `X-API-Key`; with no key a caller is
anonymous (may redact, never gets values back). Keys and roles come from `GATEWAY_API_KEYS` in
`.env.secrets` as `key:caller:role`.

| Endpoint | Body | Returns |
|---|---|---|
| `POST /redact` | `{text, system: "A"\|"B"\|"C"\|"D", lang_hint?, group_id?}` | `request_id`, `redacted_text`, `spans` (with placeholders), `held`, `hold_reasons` |
| `POST /restore` | `{request_id, text}` (restore role) | `restored_text`, `restored`, `unrestored`, `invented`, `ambiguous` |
| `POST /roundtrip` | `{text, system, task: "summarise"\|"classify_intent"\|"draft_reply"}` | every stage; the restored text only for the restore role. A held letter returns 409 and is not sent |
| `GET /health` | | detector, model, Ollama, vault and proxy status |
| `GET /review/queue`, `POST /review/{id}`, `GET /review/audit` | (restore role) | held letters; approve, reject, unmask or mark missed; the audit trail |
| `GET /demo/info`, `/demo/samples`, `/demo/results` | | live LLM and model, sample letters, dev results |

Errors are always `{"error": {"code", "message"}}` and never contain the input text. Letters that share
one prompt can pass the same `group_id`, so `[NAME_1]` can never mean two people.

```sh
curl -s localhost:8000/redact -H "Content-Type: application/json" \
  -d '{"text":"I am Rajesh Kumar, PAN AKRPK4821M","system":"C"}'
```

---

## Configuration

Settings go in `.env` and secrets in `.env.secrets` (both git-ignored; see `.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `DETECTOR_MODE`, `PROXY_MODE` | `stub` | `pipeline` runs the real detector and LLM (`scripts/demo.py` sets this) |
| `DEMO_MODE` | off | `true` creates the two demo roles and serves their keys to localhost only |
| `GATEWAY_API_KEYS` | none | `key:caller:role` entries; roles `redact` or `restore` |
| `SYNTHETIC_ONLY` | `true` in `.env.example` | must be `true` before Gemini can be used |
| `LLM_PROVIDER` | `auto` | `auto` (Ollama, then llama.cpp, then stub), `ollama`, `llamacpp`, `stub` or `gemini` |
| `OLLAMA_MODEL` | `qwen3.5:4b` | if not installed, the closest installed Qwen3.5 is used (2b on small CPUs) |
| `PII_MODEL_ID`, `PII_MODEL_THRESHOLD` | `urchade/gliner_multi_pii-v1`, `0.35` | detector model and its threshold |
| `ESCALATE_LOW`, `ESCALATE_HIGH` | `0.50`, `0.85` | the band system D sends to the local LLM |
| `HOLD_LOW`, `HOLD_HIGH` | `0.50`, `0.70` | the uncertain band that holds a letter (proposed from the dev review curve, frozen at G2) |
| `VAULT_KEY`, `VAULT_TTL_SECONDS` | random per start, `86400` | vault key (64 hex characters) and expiry |

At runtime the detector runs with `HF_HUB_OFFLINE=1`, so it never reaches the internet.

---

## Tests and quality checks

```sh
uv run pytest                                   # 383 tests: unit, contract, gateway, evaluation, security; no model or network needed
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict contracts idformats api eval pipeline
cd ui && npm test && npm run build              # UI tests (code-point highlighting, placeholders) and type-checked build
```

`make test` and `make lint` run the Python checks; CI runs them on every push. The product UI was also
walked through in headless Chrome at desktop and phone widths with no console errors.

---

## Dataset

2,000 synthetic letters (train 1,212, dev 396, test 392) in six languages and seven document types, with
exact character offsets for every value. Names and addresses come from Faker per locale; IDs are
checksum-valid but belong to nobody. 35% of letters carry hard cases: split IDs, OCR noise, lowercase
IDs, initials and honorifics, third parties, names that are common words, addresses without postcodes,
and look-alike numbers. Test letters use their own sealed templates. Details and known gaps are in
[`docs/dataset_card.md`](docs/dataset_card.md).

---

## Repository layout

```
privacy_gateway/  the installable component (PACKAGE.md): `pip install privacy-gateway`
  gateway.py      public surface: Gateway.redact / guard / restore / chat
  engine/         normalise, rules (A), model (B), detect and merge (C), escalate (D), tokenise and restore,
                  vault, hold, LLM adapter with the outbound check, onnx_ner (the model without PyTorch)
  idformats/      ID generators and validators: india.py, eu.py, internal.py (account, policy, claim)
  contracts/      shared Pydantic contracts: spans, entity types, placeholder labels, dataset records, API
  packs.py        model packs: install, list, choose (the weights are not in the Python package)
  llm_client.py   the answering LLM: any OpenAI-compatible endpoint
  server.py       the component as an HTTP service with an OpenAI-compatible endpoint (Dockerfile.component)
  cli.py          `privacy-gateway pack install|list|use`, `redact`, `doctor`, `serve`
api/            gateway service: contract endpoints, roles, audit, safe logging, product and review endpoints
datagen/        synthetic letter generator and templates (main and sealed test-only)
evaluation/     run.py: scores the systems and saves predictions
eval/           report, bootstrap, pass marks, review curve, privacy run, data check, label review, guard
ui/             the product UI (React, TypeScript, Vite)
app/            the earlier single-page demo (make demo-lite)
data/splits/    train, dev and test JSONL (committed) and the test hash
docs/           results, dataset card, contracts, findings, architecture, project brief
tests/          unit, contract, gateway and evaluation tests
scripts/        demo.py (start the product), status.py (tracker status), build_model_pack.py (ONNX model
                pack from the checkpoint), compare_model_packs.py (does a pack detect what PyTorch detects?)
```

Until 6 Dec 2026 `engine/`, `idformats/` and `contracts/` were the top-level folders `pipeline/`,
`idformats/` and `contracts/`. Older documents (TRACKER.md, the project brief) still use those names.

---

## Limitations and known issues

- **All data is synthetic.** Results are not evidence of performance on real traffic. Real letters are
  longer, messier and less evenly mixed.
- **Placeholders are still personal data under GDPR** (and the DPDP Act), because the vault can reverse
  them. The encrypted vault is a design choice, not a compliance claim.
- **Indirect identifiers are out of scope.** A rare job title plus a small town can identify someone
  without any labelled detail.
- **United States identifiers were added after the evaluation** (`privacy_gateway/idformats/us.py`, 7 Dec
  2026): Social Security number, ITIN, EIN, routing number, passport and phone. They have unit tests but
  no synthetic letters and no score. On the dev split they fire five times, each on an Indian phone number
  that was already masked. The sealed test split was scored before they existed.
- **Drift.** New ID formats or new letter types need re-testing before anyone relies on these numbers.
- **Dev numbers are optimistic**, because the rules were written against the same templates. The sealed
  test split, scored once on 1 December, is the fair measure.
- **The vault is a local SQLite file, not Postgres.** It is encrypted and survives restarts, but the review
  queue and the restore audit are still in memory. The deployment design is Postgres on an internal
  network with a KMS-held key.
- **Next steps:** small-LLM-only system (B-LLM), the full 200-letter round-trip study with human scoring, spelled-out digits, TLS and a
  KMS for a shared (non-localhost) deployment.
- **Dataset gaps found while building:** account numbers are never 10 digits, so the "account number
  shaped like a mobile number" case is fixed in code but not measured; 5 of 101 German tax IDs in train
  and dev break the official digit-repetition rule (they are still masked, as shape-only).
- **Speed:** on a laptop CPU the local LLM takes 20-60 s per reply and system D about 5 s per letter.

---

## Team and further documents

Built by Sahana Ganeshvel and Suraj Surve, reviewed by Prajakta and Siddhant (GenAI Protos).

| Document | What |
|---|---|
| [`docs/handover.md`](docs/handover.md) | handover summary: answer, deliverables, how to run and reproduce, open items |
| [`docs/deployment.md`](docs/deployment.md) | Docker deployment: setup, smoke test, configuration, backups, removal |
| [`docs/security.md`](docs/security.md) | threat model: each threat, its control and the test that proves it |
| [`docs/results/dev/report.md`](docs/results/dev/report.md) | full dev results with intervals |
| [`docs/results/dev/privacy_run.md`](docs/results/dev/privacy_run.md) | what would have left the network |
| [`docs/dataset_card.md`](docs/dataset_card.md) | how the data was made, counts, known gaps |
| [`docs/contracts.md`](docs/contracts.md) | span, entity, placeholder and API contracts |
| [`LICENSES.md`](LICENSES.md) | licences of the models and key dependencies |
| [`docs/mvp_case_study.pdf`](docs/mvp_case_study.pdf) | MVP case study (also Word) |
| [`docs/mvp_document.pdf`](docs/mvp_document.pdf) | MVP functional and technical document (also Word) |
| [`docs/mvp_report_raw.pdf`](docs/mvp_report_raw.pdf) | MVP report (also Word) |
| [`docs/mvp_blog.pdf`](docs/mvp_blog.pdf) | blog post (also Word) |
| [`PACKAGE.md`](PACKAGE.md) | the installable engine, its model packs and the drop-in service |
| [`TRACKER.md`](TRACKER.md) | tasks, gates, decisions, changelog |
