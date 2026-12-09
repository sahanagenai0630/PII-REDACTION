# Handover: PII redaction before LLM (Privacy Gateway POC)

For Prajakta and Siddhant (leads) · from Sahana and Suraj · 30 Nov 2026 · branch `suraj` (contains all of `sahana`)

Synthetic data only. Nothing in this repository is real customer data, and no result here is evidence
of performance on real traffic.

## 1. What was asked, and the answer

**Question:** can a small, locally run detector catch personal data well enough to sit in front of an
external LLM, and does it beat plain rules?

**Answer, in short:**

- **A small local model plus rules (system C, hybrid) is the best of the systems tested.** On the dev
  letters it masks 99.8% of personal details at 98.3% precision; only 1.3% of letters have a detail not
  fully masked, against 4.8% for rules alone and 33.6% for the model alone.
- **Rules alone break as soon as letters get messy.** IDs split by a space or line break: rules mask 8.2%,
  the hybrid 90.9%. OCR noise in IDs: 26.0% against 88.7%. A whole letter in lowercase: 63.4% against
  98.2% (`eval/robustness.py`, 150 dev letters).
- **The fair test on unseen wording was run once on 1 Dec (G3), after the leads' sign-off.** The hybrid
  masks 93.1% of personal details (rules: 68.7%), but about 1 in 10 letters (37 of 392) would still have
  reached the LLM with a value showing: mostly Hindi names and partial account or card numbers in new
  phrasings. It misses the pass marks for checksum IDs (98.8%) and names (90.7%); everything else passes.
  Details: [POC README → Final test result](poc/README.md#final-test-result).
- **With the safety net, nothing leaked on dev:** C plus the outbound check plus the human-review hold sent
  **0 personal values** out across 396 dev letters. The cost is reviewer time: about 43% of letters are held.
- **Not ready for real data yet.** Hindi in Devanagari is the weak spot, and all numbers are synthetic.

Details: [POC README → Results](poc/README.md#results), [findings.md](findings.md), [security.md](security.md).

## 2. What is delivered

| Deliverable | Where |
|---|---|
| Working gateway: detect → redact → outbound check → LLM → restore, with roles, vault, hold and review | `api/`, `privacy_gateway/engine/` |
| Product UI: Live redaction, Review queue, Results, How it works | `ui/` (React); served by the gateway |
| Four detection systems: A rules, B model, C hybrid, D hybrid + local LLM check | `privacy_gateway/engine/rules.py`, `model.py`, `detect.py`, `escalate.py` |
| Synthetic dataset: 2,000 letters, 6 languages, 18 identifier types, sealed test split | `data/splits/`, [dataset_card.md](dataset_card.md) |
| Evaluation: recall by type and language with CIs, privacy run, review curves, robustness | `eval/`, `evaluation/`, `docs/results/` |
| Security: threat model, encrypted vault, no-egress and vault tests | [security.md](security.md), `tests/security/` |
| Docker deployment: proxy, gateway, local LLM; core services without internet; smoke test | `Dockerfile`, `docker-compose.yml`, `deploy/`, [deployment.md](deployment.md) |
| Docs: README, findings, dataset card, contracts, explain-back, architecture, licences | `README.md`, `docs/`, `THIRD_PARTY_LICENSES.md` |
| Tests | 368 Python tests (`make test`), 5 UI tests (`cd ui && npm test`), deployment smoke test (`make deploy-test`, 12 checks) |

## 3. How to run it

Two ways, both on one machine:

| | Command | Needs |
|---|---|---|
| **Docker (recommended for the handover demo)** | `make deploy-setup` once, then `make deploy`, open <http://localhost:8000>, `make deploy-test` | Docker with Compose and buildx, about 17 GB disk; internet only for setup. Tested 30 Nov: 12 of 12 smoke checks passed |
| From source | `make setup && make model`, `ollama pull qwen3.5:4b`, then `make demo` | Python 3.11/3.12, uv, Node 20+, Ollama |

Full steps: [deployment.md](deployment.md) (Docker) and the POC README's [Quick start](poc/README.md#quick-start) (source).

## 4. Reproducing the results (for the lead who checks)

From a fresh clone, from source:

```sh
make setup && make model
uv run python -m evaluation.run --split dev --systems ABC     # about 15 min on CPU; D adds about 30 min more
make report SPLIT=dev
uv run python -m eval.privacy_run --split dev --systems A,B,C
uv run python -m eval.robustness --split dev
uv run python -m eval.robustness_adversarial --split dev
```

Compare `docs/results/dev_results.md` with the committed file. The dataset hash must match
`data/splits/test.sha256`. The test split is refused by every loader until G3 (see §6).

## 5. Key decisions

| Decision | Why |
|---|---|
| Local LLM (Ollama, Qwen3.5-4B) by default; Gemini opt-in only | Gemini's free tier hit quota (429) and overload (503) errors. Of the local models tried, qwen3.5:4b was the only one that answered in the letter's language and as the bank |
| Detector model GLiNER multi-PII (Apache-2.0, CPU) | Multilingual, zero-shot PII labels, about 0.5-0.7 s per letter on CPU |
| Sealed test-only templates instead of LLM paraphrasing | Measures unseen wording. The rules scored 99% on their own templates |
| Hybrid combines two fixes (30 Nov): keep the whole ID when a rule matches part of it (union, model ID guesses down to 0.35), and a model ID guess must have the ID's shape | The first raised split IDs from 60.7% to 90.9% masked; the second stops ticket and order numbers being masked as PAN. Dev precision 98.3%; `model_id_min_score` 0.60 → 0.35 in `configs/thresholds.yaml` still to be agreed before G2 sign-off |
| Vault: encrypted SQLite file (Docker volume), not Postgres | Simple, persistent, encrypted per request. Postgres remains the production design |
| Fail closed everywhere | No vault key, no start; a shape-only ID is still masked; an unsure letter is held; any visible ID in the prompt blocks the call |

The full decision log is in [`TRACKER.md`](../TRACKER.md).

## 6. Open items for the leads

| # | Item | Owner | Status |
|---|---|---|---|
| 1 | **G2:** freeze the pass marks and D thresholds (project brief §9) | leads (DPO persona) | waiting |
| 2 | **G3:** the single final run on the sealed test split, A to D, on the final code (the 26 Nov run is set aside) | leads, then team | waiting. `make final-check`, then `ALLOW_TEST_SPLIT=G3 make final-run` after G2 is marked passed |
| 3 | **System D re-run** on dev with the final detection (its README numbers are from Sahana's 30 Nov run without the ID-shape check) | team | about 35 min on CPU, or faster with a GPU or an API. D sends unredacted context to the LLM, so an external API is for synthetic data only |
| 4 | **G1, D1-D12:** decisions still marked `proposed` in the tracker; Sahana to confirm the final detection (ID-shape check kept) and `model_id_min_score` 0.35 in `configs/thresholds.yaml` | leads, Sahana | waiting |
| 5 | Project document (13 sections) and demo rehearsal (P3-08, P3-10) | Sahana | open |

## 7. Known limitations

- Synthetic data only. Real letters need validation in a client-controlled environment.
- Hindi in Devanagari: about 10% of dev Hindi letters still have a detail not fully masked.
- The review hold costs reviewer time (about 43% of letters held for C on dev).
- The review queue and the restore audit are in memory and reset on restart. The vault persists.
- CPU only: an LLM reply takes 20-90 s. System D takes about 5 s per letter.
- Placeholders are reversible, so the vault is still personal data under GDPR and the DPDP Act. It is a
  design control, not a compliance claim. Indirect identifiers are out of scope.

## 8. Secrets and resources

| Item | Where | At handover |
|---|---|---|
| `VAULT_KEY` | `.env.secrets` (git-ignored, owner-only) on the demo machine | keep it with the vault, or delete both together |
| Gemini API key | `.env.secrets`, if one was added | not used by the Docker stack; **revoke it** in Google AI Studio after the handover |
| Demo role keys | generated at every gateway start, handed to the local browser only | nothing to revoke |
| Containers and volumes | `privacy-gateway_*` | `make deploy-down`; remove volumes as in [deployment.md](deployment.md#removing-everything) |
| Host Ollama service | system service on the demo machine | `sudo systemctl stop ollama` (and `disable`) if no longer needed |

## 9. Contacts

Sahana and Suraj (owners) · Prajakta and Siddhant (leads). Task history and gates: [`TRACKER.md`](../TRACKER.md).
