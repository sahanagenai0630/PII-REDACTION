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

---

## Contents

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

## Status at a glance

| Part | State |
|---|---|
| Four detection systems: **A** rules, **B** model, **C** hybrid, **D** hybrid + local LLM check | Built and evaluated on dev |
| Placeholders, encrypted vault, restore with "invented" and "ambiguous" flags | Built |
| Outbound check that blocks any identifier still visible | Built |
| Hold for human review, review queue with audit | Built |
| Restore role, restore audit, logs that never carry values | Built |
| Product UI (live redaction, review queue, results, how it works) | Built |
| Privacy run, review-layer curve, generated-data leak check | Built, run on dev |
| Single final run on the sealed test split | Waiting for the leads (see [Results](#results)) |
| Postgres vault, network isolation test, small-LLM-only system (B-LLM), round-trip quality study | Not built yet |

---

## Results

All results below are on the **dev split**: 396 synthetic letters in six languages, CPU only (Intel
i7-8665U, 8 threads, no GPU). Each number has a 95% confidence interval in
[`docs/results/dev/report.md`](docs/results/dev/report.md).

> **Read these as an upper bound.** The dev letters share sentence templates with the letters the rules
> were written against. Letters in new wording are in the sealed test split. See
> [About the test split](#about-the-test-split).

### Headline numbers

| | A · Rules | B · Model | C · Hybrid | D · Hybrid + LLM check † |
|---|---|---|---|---|
| **Personal details masked** | 99.1% | 89.8% | **99.8%** | 99.8% |
| Names masked | 97.7% | 91.7% | **99.8%** | 99.8% |
| Addresses masked | 98.3% | 66.7% | 98.3% | 98.3% |
| Precision (masks on real personal details) | 100.0% | 94.5% | 96.8% | 98.1% |
| Letters with at least one detail not fully masked | 4.8% | 33.6% | **1.3%** | 1.3% |
| Time per letter (CPU) | 2 ms | 0.7 s | 0.7 s | 4.8 s |

† D was last evaluated on 26 Nov, before the 29 Nov hybrid merge fix (D builds on C). Its column is from
that earlier code and will be refreshed when D is re-run. A, B and C are from 29 Nov.
C's precision fell from 98.1% to 96.8% with the fix: it now keeps the model's lower-confidence ID guesses
(down to 0.35), so it masks some order and reference numbers too. That is the price of masking IDs
written with extra hyphens, line breaks or look-alike letters (see [Robustness](#robustness)).

### What would actually have left the network

The **privacy run** sends every dev letter through the real redacted path: the real tokeniser, the real
hold logic, the real outgoing prompt and the real outbound check. A held letter or a blocked prompt never
leaves. Every personal value in a letter is treated as a canary and searched for in what would be sent.

| | A · Rules | B · Model | C · Hybrid | D · Hybrid + LLM check † |
|---|---|---|---|---|
| **Personal values observed outbound** | 19 (names) | 30 | **0** | 0 |
| Values left partly visible (for example a city with the street masked) | 1 | 7 | 2 | 4 |
| Letters held for a human | 40% | 60% | 42% | 34% |

Source: [`docs/results/dev/privacy_run.md`](docs/results/dev/privacy_run.md).

### Does the hybrid beat plain rules?

Paired bootstrap, 1,000 resamples of letters, 95% interval:

| Comparison | Names, exact spans | Names, characters covered | Addresses |
|---|---|---|---|
| C − A | **+1.7 points** (0.6 to 2.9) | **+2.1 points** (1.1 to 3.2) | no clear difference |
| D − A † | **+1.7 points** (0.6 to 2.9) | **+2.1 points** (1.1 to 3.2) | no clear difference |

So the hybrid beats rules on names, with an interval that excludes zero. On addresses it does not.

### What the local LLM check (D) adds

On dev, D sent 118 uncertain spans to the local Qwen model. It confirmed 117, unmasked 1, and failed on
none. So D catches nothing that C misses. Its value is **review workload**: because confirmed spans are
no longer "uncertain", D held 34% of letters for a human instead of C's 44% (26 Nov code), still with 0 values outbound. It
costs about 4× the time per letter on CPU.

### Robustness

IDs rewritten in tricky or hostile ways (120 dev letters, 421 IDs per row; `eval/robustness.py`). Share
still fully masked:

| How the IDs were written | A · Rules | B · Model | C · Hybrid |
|---|---|---|---|
| Unchanged | 100% | 91.2% | **100%** |
| Zero-width characters, full-width or Devanagari digits | 100% | 91.2% | **100%** |
| Extra hyphens | 23.8% | 92.2% | **93.8%** |
| Split over two lines | 2.6% | **90.3%** | 89.8% |
| Lowercase | 67.9% | 91.7% | **97.6%** |
| Cyrillic look-alike letters | 24.5% | 92.4% | **93.6%** |

Rules alone break on formatting they were not written for. Before the 29 Nov merge fix the hybrid fell
to 62.9% on line-split IDs: a rule matched part of the ID, won the merge, and the model's span over the
whole ID was dropped. The hybrid now keeps the union of both, and keeps the model's ID guesses down to
the model's own threshold.

### Where it is weakest

- **Hindi in Devanagari**: 9.6% of Hindi letters still have a detail not fully masked under C and D (all
  other languages: 0%). The model alone finds only 34% of Hindi names.
- **Held share**: a third or more of letters are held for review, mostly because the synthetic letters
  contain deliberate look-alike numbers (order and transaction numbers shaped like Aadhaar). The real
  mix of such numbers is unknown.

### About the test split

The test split (392 letters) uses sentence templates the rules were never written against. Under the
project rules it is scored **once**, after the pass marks are frozen (30 Nov). A run was made on 26 Nov
with an earlier version of the code, before that freeze. It suggested that rules drop sharply on unseen
wording (about 69% of details masked) while the hybrid holds up better. That run is **provisional**: the
leads will decide whether it counts, and the code has changed since. Its tables are in
[`docs/results/test_results.md`](docs/results/test_results.md).

---

## How it works

![Architecture of the Privacy Gateway](docs/architecture/arch.svg)

**In one sentence:** personal details are swapped for placeholders inside the network, anything uncertain
waits for a person, the outgoing text is checked once more, the LLM only ever sees placeholders, and the
real values are put back afterwards for people allowed to see them.


| Step | What it does | Code |
|---|---|---|
| Normalise | Unicode NFKC, removes zero-width characters, turns digits from any script (Devanagari ७३९४, full-width) into 0-9, and keeps an exact offset map back to the original | `pipeline/normalise.py` |
| **A · Rules** | Patterns plus checksums (Verhoeff, Luhn, IBAN mod-97, ISO 7064, NIR key, DNI mod-23) plus cue words in six languages. An ID that fails its checksum is still masked when its shape is distinctive or a cue word is near | `pipeline/rules.py` |
| **B · Model** | [GLiNER multi-PII](https://huggingface.co/urchade/gliner_multi_pii-v1) (mDeBERTa-v3 backbone, about 300M parameters, Apache-2.0), CPU only, offline, long letters split into chunks | `pipeline/model.py` |
| **C · Hybrid** | Rules for structured IDs, the model for names, addresses and dates of birth, merged by priority and length | `pipeline/detect.py` |
| **D · Hybrid + LLM check** | C, then model spans scored 0.50-0.85 go to a local Qwen3.5 model (Ollama) with 200 characters of context, thinking off, a fixed JSON schema. It can only unmask. A timeout, invalid JSON or unknown type keeps the mask | `pipeline/escalate.py` |
| Placeholders | `[NAME_1]`, `[PAN_1]`, `[ACCT_1]`, `[PHONE_1]` … The same value gets the same placeholder. Placeholder-like text already in the letter is never reused | `pipeline/tokenise.py` |
| Vault | Placeholder map per request, AES-256-GCM encrypted and bound to its request id, 24 h expiry, never logged. `make demo` keeps it in an owner-only SQLite file (`data/vault/vault.db`, key in `.env.secrets`) so it survives restarts | `pipeline/vault.py` |
| Hold | Holds a letter for a human if a model span is uncertain, something personal-looking is still visible after redaction, a Hinglish name was found with low confidence, or an ID-shaped number fails its checksum with no cue | `pipeline/hold.py` |
| Outbound check | Re-scans the exact outgoing prompt; any identifier still visible blocks the call | `pipeline/llm.py` |
| LLM | Local first: Ollama Qwen3.5, then llama.cpp, then an offline stub. Gemini only on request and only with `SYNTHETIC_ONLY=true` | `pipeline/llm.py` |
| Restore | Puts values back for the restore role only, with an audit row. Accepts `[NAME_1]`, `NAME_1`, `[name 1]`, `[ NAME-1 ]`. Placeholders the model invented (`[DATE_1]`) or without a number (`[NAME]`) are flagged, never guessed | `pipeline/tokenise.py`, `api/` |
| Gateway | Contract endpoints, roles, restore and review audit, one error format that never echoes the input, logging through an allow-list | `api/` |

**Identifiers covered (18 types).** Name, address, date of birth. India: PAN, Aadhaar, IFSC, UPI ID,
mobile. EU: IBAN, German tax ID, French social security number (NIR), Spanish DNI/NIE, phone. Both: card
number, email, account number (including partial ones such as "account ending 4521"), policy number,
claim number.

**Languages.** English, Hindi (Devanagari), Hinglish (romanised Hindi), German, French, Spanish. Hindi
and Hinglish are always reported as separate rows.

---

## The product

The gateway serves a React UI on <http://localhost:8000>.

- **Live redaction.** Pick a synthetic sample letter (or edit one) and a system, A to D, then run it. An
  animated pipeline shows each step and where the network boundary is. Four linked panels show the
  original letter with every detail highlighted, the text sent to the LLM, the LLM's reply and the
  restored reply. Hover over any detail to see its type, which detector found it, its confidence and
  whether its checksum passed. A table below lists every placeholder.
- **Case officer and viewer.** The switch at the top right signs you in as one of two demo roles. A case
  officer (restore role) sees the restored reply, and every restore is audited. A viewer can use the LLM
  but never gets real values back: the restored panel stays locked.
- **Review queue.** Held letters wait here. A reviewer can unmask a wrong highlight, select missed text to
  mask it, then approve and send, or reject. Every action goes to an audit trail that never contains
  values.
- **Results.** The dev results: headline numbers per system, hybrid versus rules, what would have left
  the network, share of details masked per type with intervals (chart or table), and a per-language view.
- **How it works.** The flow, the guarantees and the limitations.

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
| `uv run python -m eval.robustness --split dev` | IDs rewritten in tricky or hostile ways (zero-width characters, foreign digits, look-alike letters, line breaks); share still masked per system (about 10 min) | `docs/results/dev/robustness.*` |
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
uv run pytest                                   # 342 tests: unit, contract, gateway, evaluation; no model or network needed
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
api/            gateway: contract endpoints, roles, audit, safe logging, product and review endpoints
pipeline/       normalise, rules (A), model (B), detect and merge (C), escalate (D), tokenise and restore,
                vault, hold, LLM adapter with the outbound check
idformats/      ID generators and validators: india.py, eu.py, internal.py (account, policy, claim)
contracts/      shared Pydantic contracts: spans, entity types, placeholder labels, dataset records, API
datagen/        synthetic letter generator and templates (main and sealed test-only)
evaluation/     run.py: scores the systems and saves predictions
eval/           report, bootstrap, pass marks, review curve, privacy run, data check, label review, guard
ui/             the product UI (React, TypeScript, Vite)
app/            the earlier single-page demo (make demo-lite)
data/splits/    train, dev and test JSONL (committed) and the test hash
docs/           results, dataset card, contracts, findings, architecture, project brief
tests/          unit, contract, gateway and evaluation tests
scripts/        demo.py (start the product), status.py (tracker status)
```

---

## Limitations and known issues

- **All data is synthetic.** Results are not evidence of performance on real traffic. Real letters are
  longer, messier and less evenly mixed.
- **Placeholders are still personal data under GDPR** (and the DPDP Act), because the vault can reverse
  them. The encrypted vault is a design choice, not a compliance claim.
- **Indirect identifiers are out of scope.** A rare job title plus a small town can identify someone
  without any labelled detail.
- **Drift.** New ID formats or new letter types need re-testing before anyone relies on these numbers.
- **Dev numbers are optimistic**, because the rules were written against the same templates. The sealed
  test split is the fair measure and is still to be run under the final rules.
- **The vault is a local SQLite file, not Postgres.** It is encrypted and survives restarts, but the review
  queue and the restore audit are still in memory. The deployment design is Postgres on an internal
  network with a KMS-held key.
- **Not built yet:** small-LLM-only system (B-LLM), round-trip quality study, spelled-out digits, TLS and a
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
| [`TRACKER.md`](TRACKER.md) | tasks, gates, decisions, changelog |
