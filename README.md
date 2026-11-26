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

**LLM (no API keys, no quotas):** the gateway picks the LLM itself, local first (`LLM_PROVIDER=auto`):

1. **Ollama + `qwen3.5:4b`** (default). Ollama runs as a system service and loads the model on demand.
   Install once: `ollama pull qwen3.5:4b`.
2. **llama.cpp `llama-server`** with any GGUF, if Ollama isn't running:
   `make llm LLAMA_SERVER=/path/to/llama-server LLM_GGUF=/path/to/model.gguf`.
3. **Offline stub** if no local LLM is up (labelled clearly in the UI).

Gemini is never picked automatically. To use it, set `LLM_PROVIDER=gemini` and put `GEMINI_API_KEY` in
`.env.secrets`. In testing it failed: the free key ran out of quota (429) and the model returned "high
demand" errors (503). The external-API path also adds network, quota and availability risk.

Why `qwen3.5:4b`: a bake-off on the Hindi and Spanish demo letters (CPU, i7-8665U):

| Model | Speed per reply | Result |
|---|---|---|
| llama.cpp Qwen3-1.7B Q4_K_M | 8–11 s | replied in English; rewrote the Hindi letter as the customer |
| Ollama Qwen3.5-0.8B | 10–15 s | right language, but wrote as the customer |
| **Ollama Qwen3.5-4B** | 26–65 s | right language, right role, placeholders kept |

All 7 demo letters with Qwen3.5-4B: 0 real values in prompts or replies, 0 invented placeholders, every
used placeholder restored, 21–61 s per round trip on CPU. For faster demos set `OLLAMA_MODEL=qwen3.5:0.8b`.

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
