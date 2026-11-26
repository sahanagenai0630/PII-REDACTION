# PII Privacy Filter: redact personal data before it reaches an LLM

A proof of concept for banks and insurers. A small **privacy filter runs inside the network**. Before a
customer letter is sent to an LLM, it finds the personal data (names, phone numbers, PAN, Aadhaar, account
numbers, IBANs, addresses and more) and swaps it for placeholders. The LLM answers using the placeholders,
and the filter puts the real values back. The real values never leave the filter.

```
Before:    Dear Sir, I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 7394 2618 0533 ... account ending 4521 ...
Sent out:  Dear Sir, I am [NAME_1], PAN [PAN_1], Aadhaar [AADHAAR_1] ... account ending [ACCT_1] ...
LLM reply: Dear Mr./Ms. [NAME_1], ... the unauthorized debit from your account ending in [ACCT_1] ...
Restored:  Dear Mr./Ms. Rajesh Kumar, ... the unauthorized debit from your account ending in 4521 ...
```

**The question the POC answers:** does a small local model catch enough personal data to sit in front of
an LLM, and does it beat a plain rules-based approach? Missing one Aadhaar number is a leak, so the key
measure is **recall**: how much of the personal data gets masked.

All data in this repository is **synthetic**. No real customer data is used anywhere.

---

## Contents

1. [Results](#results)
2. [How it works](#how-it-works)
3. [Quick start](#quick-start)
4. [Using the demo](#using-the-demo)
5. [API](#api)
6. [Reproducing the evaluation](#reproducing-the-evaluation)
7. [Configuration](#configuration)
8. [Repository layout](#repository-layout)
9. [Limitations](#limitations)
10. [Documentation](#documentation)

---

## Results

Three detectors were compared on 2,000 synthetic letters in six languages. The **test split** (392 letters)
uses sentence templates the rules were never written or tuned against, and it was run once with no tuning
afterwards. CPU only (Intel i7-8665U, 8 threads, no GPU).

| | A · Rules | B · Small model | C · Hybrid |
|---|---|---|---|
| **Masked recall** (value fully hidden) | 68.7% | 87.9% | **93.4%** |
| Names | 35.3% | 88.9% | **89.9%** |
| Letters with at least one leak | 83.7% | 38.8% | **23.7%** |
| Precision | 97.9% | 94.5% | 96.5% |
| Latency per letter | 1 ms | 470 ms | 471 ms |

**What this shows**

- **Rules only work on wording they have seen.** On the dev split (the wording they were tuned on) rules
  reach 99.1%. On unseen wording they fall to 68.7%, mostly by missing names (35%) and partial account
  numbers (41%).
- **The small model generalises**, but it misses structured IDs that rules catch with checksums.
- **The hybrid is best overall.** It reaches 100% on PAN, Aadhaar, IBAN, IFSC, UPI, phones, email, policy
  and claim numbers, and on the German, French and Spanish national IDs.
- **It is not safe as the only control yet.** 23.7% of test letters still leak at least one value. The weak
  spots are Hindi in Devanagari (68% recall, about half the names missed) and partial account numbers in
  unfamiliar phrasing (79%).

Full tables by identifier type and language, with 95% bootstrap confidence intervals, are in
[`docs/results/test_results.md`](docs/results/test_results.md) and
[`docs/results/dev_results.md`](docs/results/dev_results.md). Discussion and next steps are in
[`docs/findings.md`](docs/findings.md).

**LLM round trip:** all 7 demo letters went through the local LLM (Qwen3.5-4B via Ollama). No real value
appeared in any prompt or reply, no placeholders were invented, and every placeholder the LLM used was
restored. It took 21–61 s per letter on CPU.

---

## How it works

![Architecture](docs/architecture/arch.svg)

```
letter ─► normalise ─► detect (A | B | C) ─► placeholders ─► egress guard ─► LLM ─► reply with placeholders
                                                  │                                        │
                                   encrypted vault (AES-256-GCM, 24 h) ───────► restore ◄──┘
```

| Step | What it does | Code |
|---|---|---|
| Normalise | Unicode NFKC, removes zero-width characters, keeps an offset map back to the original text | `pipeline/normalise.py` |
| **A · Rules** | Regex plus checksums (Verhoeff, Luhn, IBAN mod-97, ISO 7064, DNI mod-23, NIR key) plus cue words. A shape match whose checksum fails is still masked when a cue word is near ("fail closed") | `pipeline/rules.py` |
| **B · Model** | [GLiNER multi-PII](https://huggingface.co/urchade/gliner_multi_pii-v1): mDeBERTa-v3, about 300M parameters, multilingual, zero-shot, CPU-only, runs offline | `pipeline/model.py` |
| **C · Hybrid** | Rules for structured IDs, the model for names, addresses and dates of birth, merged by priority | `pipeline/detect.py` |
| Placeholders | `[NAME_1]`, `[PAN_1]`, `[ACCT_1]` … The same value always gets the same placeholder within a request | `pipeline/tokenise.py` |
| Vault | Per-request map, AES-256-GCM encrypted, 24 h expiry, in memory, never logged | `pipeline/vault.py` |
| Egress guard | Re-scans the outgoing prompt and blocks the call if any structured ID is still visible | `pipeline/llm.py` |
| LLM | Picked automatically, local first (see [Configuration](#configuration)) | `pipeline/llm.py` |
| Restore | Puts values back. Accepts `[NAME_1]`, `NAME_1`, `[name 1]`. Flags placeholders the LLM invented and never guesses them | `pipeline/tokenise.py` |

**Covered identifiers (18 types):** name, address, date of birth · India: PAN, Aadhaar, IFSC, UPI ID,
mobile · EU: IBAN, German tax ID, French NIR, Spanish DNI/NIE, phone · both: card number, email, account
number (including partial ones such as "account ending 4521"), policy number, claim number.

**Languages:** English, Hindi (Devanagari), Hinglish (romanised Hindi), German, French, Spanish.

---

## Quick start

Requirements: Linux or macOS, Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), about 3 GB of free
disk space, and [Ollama](https://ollama.com) for the LLM step (optional; without it the demo uses an
offline stub).

```sh
git clone -b suraj git@github.com:sahanagenai0630/PII-REDACTION.git
cd PII-REDACTION
make setup                 # Python dependencies (CPU-only PyTorch)
make model                 # downloads the detector model once (~1.1 GB); afterwards it runs offline
ollama pull qwen3.5:4b     # the local LLM (~3.4 GB), one time
make demo                  # opens the API and UI on http://localhost:8000
```

Then open <http://localhost:8000>.

`make test` runs the 125 unit, contract and API tests. They need no model and no network.

---

## Using the demo

**Live demo tab**

1. Pick a sample letter (English, Hindi, Hinglish, German, French, Spanish, plus a hard case with OCR
   noise and a split Aadhaar) or paste your own synthetic text.
2. Pick the detector: **C · Hybrid** (default), **B · Model** or **A · Rules**.
3. Pick the LLM task: draft a reply, summarise, or classify intent.
4. Click **Redact → ask LLM → restore**. Four panels show:
   1. the detected personal data, highlighted (hover for type, source and confidence);
   2. the prompt that goes to the LLM, with placeholders only, and the egress guard result;
   3. the LLM reply, still with placeholders;
   4. the restored reply, with the real values back.
5. The table below the panels lists every placeholder, its value, which detector found it, its confidence,
   and whether a checksum passed. The pills under panel 1 show how many spans A, B and C each found.

**Detect only** skips the LLM and returns instantly.

**Evaluation tab:** the result tables for the test and dev splits, with bars, confidence intervals, a
per-language view and examples of what each system missed.

---

## API

FastAPI, documented at <http://localhost:8000/docs>.

| Endpoint | Body | Returns |
|---|---|---|
| `POST /api/redact` | `{"text", "system": "A"\|"B"\|"C", "lang"?}` | `request_id`, `redacted_text`, `spans` (offsets, type, source, score, placeholder) |
| `POST /api/restore` | `{"request_id", "text"}` | `restored_text`, `restored`, `unrestored`, `invented` |
| `POST /api/roundtrip` | `{"text", "system", "task", "lang"?}` | everything above, plus `llm_reply`, `provider`, `restored_text`; `blocked: true` if the egress guard stopped it |
| `GET /api/health` | | detector model, the LLM in use, vault size |
| `GET /api/samples` | | demo letters |
| `GET /api/results` | | evaluation results for dev and test |

`lang` is one of `en`, `hi`, `hi-Latn`, `de`, `fr`, `es`; it is guessed if left out. `task` is one of
`draft_reply`, `summarise`, `classify_intent`. Error responses never echo the input text.

```sh
curl -s localhost:8000/api/redact -H 'Content-Type: application/json' \
  -d '{"text":"I am Rajesh Kumar, PAN AKRPK4821M","system":"C"}'
```

---

## Reproducing the evaluation

```sh
make data              # regenerate 2,000 letters (seed 42) into data/splits/; the test hash must match
make eval SPLIT=dev    # A, B and C on the dev split, about 4 min on CPU
make eval SPLIT=test   # the sealed test split; run once and don't tune afterwards
```

Outputs go to `docs/results/<split>_results.{md,json}` and appear in the UI's Evaluation tab.
The test split's SHA-256 is committed in `data/splits/test.sha256` (`efe84a67e9d55c4d…`).

**Metrics.** Every metric is reported per identifier type and per language, never as one average.

| Metric | Meaning |
|---|---|
| Masked recall (primary) | the gold value is fully covered by placeholders of any type, so it did not leak |
| Typed recall | overlaps a predicted span of the same type |
| Strict recall | exact offsets and type |
| Character recall | share of sensitive characters masked |
| Precision | predicted spans that overlap some gold value |
| Letter leak rate | share of letters with at least one value not fully masked |

95% bootstrap confidence intervals resample letters. Cells with fewer than 50 entities are flagged as low
confidence.

**Dataset.** 2,000 letters: complaints, claims, detail updates, disputes, mail threads, chat messages and
forwarded mails, with exact character offsets for every value. Names and addresses come from Faker per
locale; IDs are fake but checksum-valid. 35% of letters carry hard cases: IDs split by spaces, hyphens or
line breaks, OCR noise, lowercase IDs, initials and honorifics, third parties (spouse, nominee), names that
are common words, addresses without postcodes, and 12-digit reference numbers that look like Aadhaar.
See [`docs/dataset_card.md`](docs/dataset_card.md).

---

## Configuration

Settings go in `.env` and secrets go in `.env.secrets`. Both are ignored by git; see `.env.example`.

**LLM.** The gateway picks the LLM itself, local first (`LLM_PROVIDER=auto`):

1. **Ollama with `qwen3.5:4b`** (default). Ollama runs as a system service and loads the model on demand:
   no API keys, quotas or rate limits.
2. **llama.cpp `llama-server`** with any GGUF, if Ollama is not running:
   `make llm LLAMA_SERVER=/path/to/llama-server LLM_GGUF=/path/to/model.gguf`.
3. **Offline stub** if no local LLM is up. The UI labels it clearly.

Gemini is never picked automatically. Opt in with `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in
`.env.secrets`. In testing the free tier hit its quota (429) and "high demand" errors (503).

Why `qwen3.5:4b` (bake-off on the Hindi and Spanish demo letters, CPU):

| Model | Time per reply | Result |
|---|---|---|
| llama.cpp Qwen3-1.7B Q4_K_M | 8–11 s | replied in English; rewrote the Hindi letter as the customer |
| Ollama Qwen3.5-0.8B | 10–15 s | right language, but wrote as the customer |
| **Ollama Qwen3.5-4B** | 26–65 s | right language, written as the bank, placeholders kept |

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `auto`, `ollama`, `llamacpp`, `stub` or `gemini` |
| `OLLAMA_MODEL` | `qwen3.5:4b` | use `qwen3.5:0.8b` for faster but weaker replies |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | |
| `LLAMACPP_URL` | `http://127.0.0.1:8081` | |
| `LLM_MAX_TOKENS` | `350` | reply length cap |
| `GEMINI_MODEL` | `gemini-3.8-flash` | with fallbacks on 429/503 |
| `PII_MODEL_ID` | `urchade/gliner_multi_pii-v1` | detector model |
| `PII_MODEL_THRESHOLD` | `0.35` | detector confidence threshold |
| `VAULT_KEY` | random per start | 64 hex chars to keep the vault key across restarts |
| `VAULT_TTL_SECONDS` | `86400` | vault expiry |

Run with `HF_HUB_OFFLINE=1` (the Make targets do this) so the detector never reaches the internet.

---

## Repository layout

```
app/              FastAPI gateway (main.py) and the single-page UI (static/)
pipeline/         normalise, rules (A), model (B), detect + merge (C), tokenise/restore, vault, llm
idformats/        generators and validators: india.py, eu.py, internal.py (account/policy/claim formats)
datagen/          synthetic letter generator, main templates and sealed test-only templates
evaluation/       scorer and report generator (run.py)
contracts/        shared Pydantic contracts: spans, entity types, placeholder labels, dataset records
data/splits/      train/dev/test JSONL (committed) and the test hash
docs/             findings, dataset card, results, contracts, explain-back, architecture, project brief
tests/            unit, contract and API tests
ui/               earlier React prototype (preview mode); the demo now lives in app/static/
```

---

## Limitations

- **Synthetic data only.** The results are not a claim about real traffic. Real letters need validation in
  a client-controlled environment.
- Placeholders are reversible, so the placeholder map is still **personal data under GDPR and the DPDP
  Act**. The vault is part of the design, not a compliance claim.
- **Indirect identifiers** (job title plus town, rare events) are out of scope.
- The test templates were written by the same team that wrote the rules. They are a fair check of unseen
  wording, not of truly independent text.
- Not built yet from the original plan: escalation of uncertain spans to a local LLM (system D), the
  small-LLM-only detector (B-LLM), the human review hold, the Postgres vault with audit, the network
  isolation test, the round-trip utility study, and the robustness perturbation sets.
  See [`docs/findings.md`](docs/findings.md).

---

## Documentation

| Document | What |
|---|---|
| [`docs/findings.md`](docs/findings.md) | results, what leaks, residual risk, next steps |
| [`docs/dataset_card.md`](docs/dataset_card.md) | how the synthetic data was made, counts, known gaps |
| [`docs/results/`](docs/results/) | full result tables (Markdown and JSON) |
| [`docs/contracts.md`](docs/contracts.md) | span, entity, placeholder and API contracts |
| [`docs/explain_back.md`](docs/explain_back.md) | one letter traced through every stage, with real output |
| [`docs/architecture/arch.svg`](docs/architecture/arch.svg) | architecture as built |
| [`docs/project_brief.md`](docs/project_brief.md) | the original plan, with an as-built status section |
| [`LICENSES.md`](LICENSES.md) | licences of the models and key dependencies |
| [`TRACKER.md`](TRACKER.md) | tasks, gates, decisions, changelog |
