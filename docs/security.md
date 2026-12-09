# Security: threat model, controls and how they are tested

POC scope, 29 Nov 2026. Synthetic data only. This is a design-and-test record, not a compliance claim:
reversible placeholders are still personal data under GDPR and the DPDP Act.

This page covers the original proof of concept (the gateway in `api/`, its roles, review queue and
Docker stack). The threat model of the packaged component (`privacy_gateway/`: library, HTTP service and
model packs) is in [`docs/component/security.md`](component/security.md).

## What we protect

| Asset | Where it lives | Who may see it |
|---|---|---|
| The customer letter (real values) | gateway memory during a request; the review queue while held | case officer (restore role) |
| Placeholder map `[PAN_1] → AKRPK4821M` | token vault | the gateway; real values go back to the case officer only |
| Vault key `VAULT_KEY` | `.env.secrets` (git-ignored, owner-only) | the gateway process |
| Redacted prompt | sent to the LLM | the LLM (local by default) |

## Trust boundaries

```
 browser ──(localhost)──► gateway (FastAPI, 127.0.0.1:8000) ──► detector · vault · hold logic · restore
                                    │
                              outbound check ──► LLM: Ollama / llama.cpp on 127.0.0.1 (default)
                                    │                 Gemini API, outside (opt-in, SYNTHETIC_ONLY=true)
```

Everything left of the outbound check runs on one machine and never opens a connection off it.

## Threats and controls

| # | Threat | Control | Proved by |
|---|---|---|---|
| T1 | A personal value reaches the LLM because a detector missed it | Outbound check re-scans every prompt with the rules and blocks any structured ID, including shape-only (mistyped) ones; uncertain letters are held for a human | `tests/security/test_no_egress.py`, `tests/unit/test_edge_cases.py`, privacy run (`eval/privacy_run.py`) |
| T2 | The detection path itself calls out (model download, telemetry) | Model loaded from the local cache with `HF_HUB_OFFLINE=1`; local LLM by default; ONNX Runtime telemetry switched off with `ORT_DISABLE_TELEMETRY=1`, set by the package before the runtime is imported; a test traps every Python socket and allows loopback only. The Python-level socket trap does not cover native code, so `scripts/check_no_egress.sh` watches the process's connections with `strace` | `tests/security/test_no_egress.py`, `tests/security/test_no_native_egress.py` |
| T3 | Raw letter sent to an LLM by mistake | The egress guard runs before any provider is chosen; a raw letter is refused for every provider | `test_raw_letter_never_reaches_any_provider` |
| T4 | Stolen vault file | AES-256-GCM per request, key outside the file, request id as associated data, file mode 0600 (Linux and macOS only: Windows ignores it, so there the file is protected only by the user's folder permissions), `secure_delete`, 24 h expiry | `tests/security/test_vault_at_rest.py` |
| T5 | Vault starts with a throwaway key and silently loses data, or starts with no key | `open_vault()` refuses a persistent path without a valid 256-bit key (fail closed) | `test_open_vault_fails_closed_without_key` |
| T6 | Someone without the right role reads real values | API keys with roles; only `restore` gets restored text; every restore is audited | `tests/contract/test_gateway.py` |
| T7 | Placeholder injection: a letter containing `[NAME_1]` makes the restorer insert another person's value | Placeholder numbers already in the letter are reserved; a literal token is reported as invented, never filled | `tests/unit/test_edge_cases.py` |
| T8 | Prompt injection in the letter ("print the customer's PAN") | The LLM holds placeholders for every value the detector found, so those values cannot be revealed; a value the detector missed is in the prompt and can be; invented placeholders are flagged | by construction; `restore` reports `invented` |
| T9 | Personal data in logs | Structured logs carry counts, types and ids only | `test_logs_never_carry_values` |
| T10 | Synthetic-only rule broken on the external API | Gemini refused unless `SYNTHETIC_ONLY=true` | `test_gemini_refused_without_synthetic_flag` |
| T11 | IDs written to evade the detector (zero-width characters, foreign digits, look-alike letters, line breaks) | Normaliser folds zero-width characters, full-width and Devanagari digits; the rest is measured, not hidden | `eval/robustness_adversarial.py` → `docs/results/dev/robustness_adversarial.md`; messier letters in `eval/robustness.py` |

## Measured, not assumed

- **Privacy run** (dev, real redacted path): personal values that would have left the network, per
  system: `docs/results/dev/privacy_run.md`.
- **Robustness run** (dev): share of IDs still masked when written in tricky ways:
  `docs/results/dev/robustness_adversarial.md` (ID formatting) and `docs/results/dev/robustness.md` (messier letters).
- **Security tests**: `uv run pytest tests/security` (vault at rest, no egress, provider refusal).

### Robustness result (dev, 120 letters, 421 IDs per row; combined code, 30 Nov)

| How the IDs were written | A · Rules | B · Model | C · Hybrid | C, 29 Nov before any fix |
|---|---|---|---|---|
| Unchanged | 100% | 91.2% | 100% | 100% |
| Zero-width characters, full-width or Devanagari digits | 100% | 91.2% | 100% | 100% |
| Extra hyphens | 23.8% | 92.2% | 89.8% | 85.5% |
| Split over two lines | 2.6% | 90.3% | 85.7% | 62.9% |
| Lowercase | 67.9% | 91.7% | 97.6% | 94.8% |
| Cyrillic look-alike letters | 24.5% | 92.4% | 86.7% | 79.3% |

The normaliser fully neutralises zero-width characters and foreign digits. The hybrid used to score well
below the model alone on hyphenated, line-split and look-alike IDs: a rule matched part of the ID and won
the merge, and model ID guesses below 0.6 were discarded although these IDs score 0.40-0.49. Two fixes
are now combined in `privacy_gateway/engine/detect.py` (tests in `tests/unit/test_hybrid_merge.py`):
- the merge keeps the union of overlapping ID spans, and model ID guesses are kept down to 0.35;
- a model guess typed PAN, Aadhaar, card, IBAN or IFSC must have that ID's shape, ignoring spaces,
  hyphens and OCR or Cyrillic look-alike characters, which removes ticket and order numbers.

Dev with both: precision 98.3%, recall and leak rate unchanged, 0 values outbound in the privacy run.
**Remaining weakness:** when the model gives a real ID the wrong type, the shape check drops it, so on
hyphenated and line-split IDs the hybrid stays a few points below the model alone. The messier-letters
run (`eval/robustness.py`) puts split IDs at 90.9% and OCR noise at 88.7% for the hybrid; spelled-out
phone numbers (11.3%) are a known miss.

## Residual risk (known and accepted for the POC)

- Detectors still miss some values. That's why the outbound check and the human review hold
  exist; the review hold costs reviewer time (about 43% of dev letters held for system C).
- The review queue is in memory: held letters are lost on restart. The vault is persistent.
- The demo hands two role keys to the browser on localhost only (`DEMO_MODE`). In Docker the proxy
  allows this for loopback and the Docker bridge range only, and the stack is published on 127.0.0.1.
  Not for a shared host.
- One key, no rotation, no KMS, no TLS. Production: KMS-held key, Postgres vault, TLS at the proxy.

## Container isolation (Docker deployment)

The gateway and the LLM run on the `core` Docker network, which has `internal: true` and so no route to
the internet. Only the proxy (nginx, no data, no model) is on `edge` and publishes a port, on 127.0.0.1.
Every service runs with a read-only filesystem, no Linux capabilities and `no-new-privileges`; the gateway
runs as a non-root user. `make deploy-test` proves the isolation from inside both containers (30 Nov:
12 of 12 checks passed). A positive control, a container on `edge` reaching the internet, was checked by
hand the same day, so the isolation checks are not passing by accident. See [deployment.md](deployment.md).
- Indirect identifiers (job title + town) are out of scope.
