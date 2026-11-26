# PII redaction before LLM

A synthetic-data proof of concept for detecting and redacting personal data in
banking and insurance correspondence before text is sent to an external LLM.
The project brief in [`docs/project_brief.md`](docs/project_brief.md) is the
source of truth for scope, safety rules, contracts, evaluation gates, and
deliverables.

## What this POC does

A small **privacy filter** runs inside the network. Before a prompt goes to an external LLM it finds
personal data and swaps it for placeholders; the LLM answers using the placeholders; the filter puts the
real values back. Real values never leave the process.

```
letter ─► normalise ─► detect (A | B | C) ─► placeholders ─► egress guard ─► LLM (sees [NAME_1], [PAN_1] …)
                                                │                                     │
                                  encrypted vault (AES-GCM, TTL)  ◄── restore ◄── reply with placeholders
```

| System | What it is |
|---|---|
| **A · Rules** | regex + checksums (Verhoeff, Luhn, IBAN mod-97, ISO 7064, DNI mod-23, NIR key) + cue-word lists |
| **B · Model** | [GLiNER multi-PII](https://huggingface.co/urchade/gliner_multi_pii-v1) (mDeBERTa-v3, ~300M params, Apache-2.0), zero-shot, CPU-only, offline |
| **C · Hybrid** | rules for structured IDs, model for names/addresses/DOB, merged with priority rules |

Entities: names, addresses, DOB, PAN, Aadhaar, IFSC, UPI, Indian phone, IBAN, DE tax ID, FR NIR, ES DNI/NIE,
EU phone, card, email, account (incl. "account ending 4521"), policy and claim numbers.
Languages: English, Hindi (Devanagari), Hinglish, German, French, Spanish.

## Run it

```sh
make setup        # python deps (uv)
make model        # download the local model once (~1.1 GB); afterwards everything runs offline
make demo         # UI + API on http://localhost:8000
```

The LLM step has three providers, switchable in the UI (`LLM_PROVIDER` sets the default):

| Provider | What | Setup |
|---|---|---|
| `local` (default) | llama.cpp `llama-server` with a quantized GGUF, e.g. Qwen3-1.7B-Instruct Q4_K_M (1.1 GB), on 127.0.0.1:8081 | `make llm LLAMA_SERVER=/path/to/llama-server LLM_GGUF=/path/to/qwen3-1.7b-instruct-q4_k_m.gguf` |
| `gemini` | Google Gemini API (external; synthetic data only), default `gemini-3.8-flash` with fallbacks on 429/503 | `GEMINI_API_KEY=...` in `.env.secrets` (ignored by git) |
| `stub` | deterministic offline reply for tests | none |

Every provider gets only the redacted prompt and the same egress guard. There is no silent fallback from
one provider to another. Measured on the 7 demo letters with Qwen3-1.7B on CPU (i7-8665U): 5–19 s per
round trip, 0 real values in prompts or replies, 0 invented placeholders, every placeholder the model
used was restored. The 1.7B model is weaker than Gemini: it answered Hindi and Spanish letters in English
and sometimes adds template filler such as `[Your Name]` (left as is, it is not one of our placeholders).

```sh
make data             # regenerate the 2,000 synthetic letters (seed 42) -> data/splits/
make eval SPLIT=dev   # score A/B/C on dev  -> docs/results/dev_results.{md,json}
make eval SPLIT=test  # the sealed split (run once, no tuning after)
make test             # unit + API tests
```

API: `POST /api/redact`, `POST /api/restore`, `POST /api/roundtrip`, `GET /api/health`, `GET /api/results`.

## Data

2,000 synthetic letters (complaints, claims, detail updates, disputes, mail threads, chat messages,
forwarded mails) with exact character offsets for every entity. Faker names/addresses per locale and
checksum-valid fake IDs. ~35% carry hard cases: IDs split by spaces/hyphens/line breaks, OCR noise
(`O`/`0`, `l`/`1`), lowercase IDs, initials and honorifics, third parties (spouse, nominee), names that are
common words, addresses without postcodes, and 12-digit reference numbers that look like Aadhaar.

**Template-level split:** the test letters (392) are built only from a separate set of sentence templates
(`datagen/templates_test.py`) that the rules were never written or tuned against. Dev (396) reuses the
tuning templates.

## Results (test split, sealed templates, CPU only)

Full tables with 95% bootstrap CIs: [`docs/results/test_results.md`](docs/results/test_results.md) ·
dev: [`docs/results/dev_results.md`](docs/results/dev_results.md) · also in the UI's Evaluation tab.

| | A · Rules | B · Model | C · Hybrid |
|---|---|---|---|
| Masked recall (value fully hidden) | 68.7% | 87.9% | **93.4%** |
| Names | 35.3% | 88.9% | **89.9%** |
| Letters with ≥1 leak | 83.7% | 38.8% | **23.7%** |
| Precision | 97.9% | 94.5% | 96.5% |
| Latency / letter | 1 ms | 470 ms | 471 ms |

On dev (the templates the rules were tuned on) rules score 99.1%, so **rules look great until the wording
changes**; the model generalises, and the hybrid is best on every structured ID type (100% for PAN, Aadhaar,
IBAN, IFSC, UPI, phones, email, policy and claim numbers, DE/FR/ES national IDs).

What still leaks (honest list, not tuned away after the test run):
- **Hindi in Devanagari** is the weak spot: hybrid recall 68%, names 51%; the model hardly finds Devanagari names.
- **Partial account numbers in unseen phrasing** ("last four digits 1234", "Endziffern 1234"): 79%.
- **Names** without a cue word: ~10% missed by the hybrid.
- 23.7% of test letters still have at least one leak, so this filter is **not** safe as the only control.

Recommended next steps: fine-tune the NER on the train split (especially Hindi/Hinglish names), add a
human-review hold for low-confidence letters, add a small local LLM as a second opinion, and validate on
real data inside a client-controlled environment.

Caveats: synthetic data only, not representative of real traffic; reversible placeholders are still
personal data under GDPR/DPDP; indirect identifiers are out of scope; the vault is an in-memory POC.

## Code map

| Path | What |
|---|---|
| `idformats/` | generators + validators: India (`india.py`), EU (`eu.py`), invented account/policy/claim formats (`internal.py`) |
| `datagen/` | synthetic letter generator, main and sealed test templates |
| `pipeline/` | `normalise`, `rules` (A), `model` (B), `detect` (merge, C), `tokenise` (placeholders + restore), `vault`, `llm` (Gemini + egress guard) |
| `evaluation/run.py` | scorer and report generator |
| `app/` | FastAPI service and the single-page UI (`app/static/`) |
| `contracts/` | shared Pydantic contracts (spans, entity types, placeholder labels, dataset records) |

## Local setup (original skeleton)

Requirements: Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), Docker,
and Docker Compose.

```sh
make setup
make test
make lint
make up
```

`make setup` installs the locked Python dependencies, copies `.env.example` to
`.env` if needed, and creates a local database password in the ignored
`.env.secrets` file. The Compose database is attached only to the internal
`core` network. Stop it with `make down`.

All data must be synthetic. Do not put customer information, real identifiers,
or credentials in source files, fixtures, prompts, or logs. See the project
brief before starting work; task ownership and progress are tracked in
[`TRACKER.md`](TRACKER.md).
