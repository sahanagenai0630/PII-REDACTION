# Security: threat model, controls and how they are tested

POC scope, 29 Nov 2026. Synthetic data only. This is a design-and-test record, not a compliance claim:
reversible placeholders are still personal data under GDPR and the DPDP Act.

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
| T2 | The detection path itself calls out (model download, telemetry) | Model loaded from the local cache with `HF_HUB_OFFLINE=1`; local LLM by default; a test traps every socket and allows loopback only | `tests/security/test_no_egress.py` |
| T3 | Raw letter sent to an LLM by mistake | The egress guard runs before any provider is chosen; a raw letter is refused for every provider | `test_raw_letter_never_reaches_any_provider` |
| T4 | Stolen vault file | AES-256-GCM per request, key outside the file, request id as associated data, file mode 0600, `secure_delete`, 24 h expiry | `tests/security/test_vault_at_rest.py` |
| T5 | Vault starts with a throwaway key and silently loses data, or starts with no key | `open_vault()` refuses a persistent path without a valid 256-bit key (fail closed) | `test_open_vault_fails_closed_without_key` |
| T6 | Someone without the right role reads real values | API keys with roles; only `restore` gets restored text; every restore is audited | `tests/contract/test_gateway.py` |
| T7 | Placeholder injection: a letter containing `[NAME_1]` makes the restorer insert another person's value | Placeholder numbers already in the letter are reserved; a literal token is reported as invented, never filled | `tests/unit/test_edge_cases.py` |
| T8 | Prompt injection in the letter ("print the customer's PAN") | The LLM never holds real values, only placeholders, so there is nothing to reveal; invented placeholders are flagged | by construction; `restore` reports `invented` |
| T9 | Personal data in logs | Structured logs carry counts, types and ids only | `test_logs_never_carry_values` |
| T10 | Synthetic-only rule broken on the external API | Gemini refused unless `SYNTHETIC_ONLY=true` | `test_gemini_refused_without_synthetic_flag` |
| T11 | IDs written to evade the detector (zero-width characters, foreign digits, look-alike letters, line breaks) | Normaliser folds zero-width characters, full-width and Devanagari digits; the rest is measured, not hidden | `eval/robustness.py` → `docs/results/dev/robustness.md` |

## Measured, not assumed

- **Privacy run** (dev, real redacted path): personal values that would have left the network, per
  system: `docs/results/dev/privacy_run.md`.
- **Robustness run** (dev): share of IDs still masked when written in tricky ways:
  `docs/results/dev/robustness.md`. Shown in the UI under Results → Deeper analysis.
- **Security tests**: `uv run pytest tests/security` (vault at rest, no egress, provider refusal).

### Robustness result (dev, 120 letters, 421 IDs per row; after the 29 Nov merge fix)

| How the IDs were written | A · Rules | B · Model | C · Hybrid | C before the fix |
|---|---|---|---|---|
| Unchanged | 100% | 91.2% | 100% | 100% |
| Zero-width characters, full-width or Devanagari digits | 100% | 91.2% | 100% | 100% |
| Extra hyphens | 23.8% | 92.2% | 93.8% | 85.5% |
| Split over two lines | 2.6% | 90.3% | 89.8% | 62.9% |
| Lowercase | 67.9% | 91.7% | 97.6% | 94.8% |
| Cyrillic look-alike letters | 24.5% | 92.4% | 93.6% | 79.3% |

The normaliser fully neutralises zero-width characters and foreign digits. **Fixed 29 Nov:** the hybrid
used to score below the model alone on hyphenated, line-split and look-alike IDs, for two reasons. A rule
matched part of the ID and won the merge, so the model's span over the whole ID was dropped; and the
hybrid discarded the model's ID guesses below 0.6, where these rewritten IDs score (0.40-0.49). The merge
now keeps the union of overlapping ID spans (`pipeline/detect.py`, tests in
`tests/unit/test_hybrid_merge.py`) and keeps model ID guesses down to the model's own 0.35. Cost on dev:
precision 98.1% to 96.8% (extra masked order and reference numbers); recall and leak rate unchanged,
still 0 values outbound in the privacy run.

## Residual risk (known and accepted for the POC)

- Detectors still miss some values. That's why the outbound check and the human review hold
  exist; the review hold costs reviewer time (about 42% of dev letters held for system C).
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
