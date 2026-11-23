# POC tracker: PII redaction before LLM

Single source of truth for tasks, gates and decisions. Claude updates this file as work happens (see CLAUDE.md, section 3). Humans can edit it directly too.

- Run `python scripts/status.py --me Sahana` (or `--me Suraj`) for your personal brief.
- Dates are `YYYY-MM-DD`. Status values: `todo` · `doing` · `blocked` · `at-risk` · `done` · `cut`
- Only edit the status of your own rows. Use Notes for anything about someone else's task.
- Keep table rows on one line, because the status script reads them.

---

## Gates

| Gate | Date | Condition | Status | Notes |
|---|---|---|---|---|
| G0 | 2026-11-24 | Plan sent, open items confirmed, project explained back to the leads with sample input/output, design agreed with the leads | waiting | Plan sent 22 Nov, awaiting Siddhant's reply |
| G1 | 2026-11-26 | Dataset v1 frozen, test split written, hash committed | todo | |
| G2 | 2026-11-30 | Pass marks and D thresholds frozen, end-to-end demo works | todo | |
| G3 | 2026-12-01 | One run on the test split, no tuning after | todo | |
| HANDOVER | 2026-12-04 | Project document (13 sections + model docs), demo, technical review with the leads, a lead reproduces results, Prajakta confirms completion | todo | |

---

## Decisions waiting on Siddhant

From section 11 of the dev spec. Status: `proposed` → `confirmed` or `changed`.

| # | Decision | Our proposal | Status | Notes |
|---|---|---|---|---|
| D1 | Must-mask entity list | All government and bank IDs, phone, email, card, account/policy/claim no., DOB, names, addresses (CLAUDE.md 6.2) | proposed | |
| D2 | Languages | EN, HI, Hinglish core; DE, FR, ES for the EU | proposed | |
| D3 | Pass marks | CLAUDE.md section 9 table, frozen at G2 | proposed | |
| D4 | External LLM | Gemini free tier, synthetic data only, swappable | proposed | |
| D5 | Hardware | CPU-only design; GPU column if available | proposed | Suraj to confirm his machine specs |
| D6 | Team | Owners Sahana + Suraj; leads Prajakta and Siddhant | confirmed | |
| D7 | Human review in demo | Optional whole-letter review layer, measured separately | proposed | |
| D8 | Case study | Report built to feed the template; results only after G3 | proposed | |
| D9 | Deploy phase | Not needed beyond one workstation (tick N/A), unless the leads name an environment | proposed | Playbook phase 7 |

---

## Phase 0: Plan and design (22 to 24 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P0-01 | Write plan doc and send to Siddhant | Sahana | 2026-11-22 | done | | Doc sent | Sent 22 Nov with Suraj's review |
| P0-02 | Get Siddhant's answers on D1 to D8 | Sahana | 2026-11-23 | doing | P0-01 | All decisions `confirmed` or `changed` | |
| P0-03 | Repo skeleton: uv project, ruff, pytest, Makefile, docker-compose with core (internal) and edge networks, .env.example, CI | Suraj | 2026-11-24 | todo | | `make setup test lint up` all work on a clean clone | |
| P0-04 | Shared contracts as code: Span, entity enum, dataset record, API models (Pydantic) + docs/contracts.md | Sahana | 2026-11-24 | todo | | Both agree; contract tests import them | Review with Suraj |
| P0-05 | Confirm hardware and access (CPU, RAM, GPU, Docker, Gemini API key); ask the leads for anything missing | Suraj | 2026-11-24 | todo | | Specs in D5 notes; key in .env.secrets | |
| P0-06 | Explain the project back to the leads with a sample input and expected output | Sahana | 2026-11-24 | todo | P0-01 | Leads agree understanding is right | Use the Rajesh Kumar example; Suraj joins |
| P0-07 | Design review with the leads: approach, components, data flow, alternatives | Sahana | 2026-11-24 | todo | P0-06 | Design agreed, notes in decision log | Suraj joins |
| P0-08 | Add reference docs to docs/reference/ (org brief, brand, POC approval, model benchmark) | Sahana | 2026-11-23 | done | | All four folders filled | org brief = poc-brief.md (Prajakta's assignment) + dev spec; approval = our plan doc; benchmark = case study docx/pdf + images (video removed); allow-list in .gitignore |

## Phase 1: Foundations (24 to 26 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P1-01 | idformats India: PAN, Aadhaar (Verhoeff), IFSC, PHONE_IN, UPI, CARD (Luhn), EMAIL | Suraj | 2026-11-24 | todo | P0-03 | Generators + validators + property tests pass | |
| P1-02 | idformats EU: IBAN (mod-97), DE_TAXID, FR_NIR, ES_DNI/NIE, PHONE_EU | Suraj | 2026-11-25 | todo | P0-03 | Test vectors + property tests pass | |
| P1-03 | Invented ACCOUNT/POLICY/CLAIM formats documented in idformats/internal.py | Suraj | 2026-11-24 | todo | P0-03 | Formats + generator + docstring | |
| P1-04 | Letter templates per doc type and language, incl. hard-case variants | Suraj | 2026-11-25 | todo | P0-04 | 7 doc types x 6 languages, slots only | |
| P1-05 | Gemini paraphrase step that keeps slots intact | Suraj | 2026-11-25 | todo | P1-04 | Slot-survival check passes on every output | Synthetic only |
| P1-06 | Slot filling with offsets, perturbations, multi-letter groups, canaries | Suraj | 2026-11-26 | todo | P1-01, P1-02, P1-05 | 1,500 letters; offsets verified by re-slicing | |
| P1-07 | Template-level 60/20/20 split, test hash committed, generated-data leak check | Suraj | 2026-11-26 | todo | P1-06 | G1 ready | |
| P1-08 | Rules detector (system A) incl. split-ID handling and Hinglish cues | Suraj | 2026-11-26 | todo | P1-01, P1-02 | System A scored on dev | |
| P1-09 | Model bake-off (GLiNER2-PII vs OpenMed) on 200 dev letters | Suraj | 2026-11-26 | todo | P1-06 | Choice + numbers in decision log | |
| P1-10 | Decide on Hinglish fine-tune | Suraj | 2026-11-26 | todo | P1-09 | Yes/no recorded with Hinglish NAME recall | |
| P1-11 | FastAPI gateway skeleton: 4 endpoints on a stub pipeline, roles, error format | Sahana | 2026-11-25 | todo | P0-04 | Contract tests pass | |
| P1-12 | Scorer v1: strict, lenient, char recall, doc leak, false-masking; test-split guard | Sahana | 2026-11-26 | todo | P0-04 | System A dev numbers reproduced by one command | |
| P1-13 | UI skeleton (Vite + React + TS) calling /redact, highlighter with Array.from offsets | Sahana | 2026-11-26 | todo | P1-11 | Spans highlight correctly on a Devanagari letter | |
| P1-14 | Label review of 200 letters, label error rate | Sahana | 2026-11-26 | todo | P1-06 | Rate recorded; fixes sent to Suraj before G1 | |
| P1-15 | Dataset card draft | Sahana | 2026-11-26 | todo | P1-07 | docs/dataset_card.md with counts per type and language | |

## Phase 2: Pipeline (27 to 30 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P2-01 | Normaliser with offset map and language/script tagging | Suraj | 2026-11-27 | todo | P0-04 | Round-trip offset tests pass incl. zero-width and NFKC cases | |
| P2-02 | System B wired, with language routing if needed | Suraj | 2026-11-27 | todo | P1-09, P2-01 | B scored on dev | Models offline at runtime |
| P2-03 | Hinglish fine-tune on train split (only if P1-10 says yes) | Suraj | 2026-11-28 | todo | P1-10 | Dev Hinglish NAME recall before vs after recorded | |
| P2-04 | Merger (system C) | Suraj | 2026-11-28 | todo | P1-08, P2-02 | C scored on dev | |
| P2-05 | Tokeniser: request-scoped placeholders, group numbering, HMAC same-value mapping | Suraj | 2026-11-28 | todo | P2-04 | No collisions on the 100 multi-letter groups | |
| P2-06 | Vault: Postgres schema, AES-256-GCM, HMAC, 24h expiry job, DB roles | Suraj | 2026-11-28 | todo | P0-03 | Plaintext never in DB; expiry test passes | |
| P2-07 | Restorer: tolerant matching, invented/ambiguous flags | Suraj | 2026-11-29 | todo | P2-05, P2-06 | Variant-token tests pass | |
| P2-08 | LLM proxy: Gemini + stub, egress guard, SYNTHETIC_ONLY check | Suraj | 2026-11-27 | todo | P0-03 | Planted-PAN payload blocked; refuses to start without flag | |
| P2-09 | Escalation (system D): Qwen3.5-4B via Ollama, JSON schema, fail-closed, thresholds tuned on dev | Suraj | 2026-11-29 | todo | P2-04 | D scored on dev; share of spans escalated recorded | |
| P2-10 | Network isolation test in CI | Suraj | 2026-11-29 | todo | P0-03 | Detector cannot reach the internet, test proves it | |
| P2-11 | Hold logic and leftover scan | Suraj | 2026-11-30 | todo | P2-04 | Held letters carry reasons | |
| P2-12 | Restore role check and restore/review audit tables | Sahana | 2026-11-28 | todo | P1-11, P2-06 | Restore without role returns 403; audit rows written | |
| P2-13 | /roundtrip end to end (stub and Gemini) | Sahana | 2026-11-29 | todo | P2-07, P2-08 | One letter completes with both | |
| P2-14 | UI: four panels, entity table, A/B/C/D switch, brand styling | Sahana | 2026-11-29 | todo | P1-13, P2-13 | Demo flow works on 3 sample letters | |
| P2-15 | UI: review screen for held letters | Sahana | 2026-11-30 | todo | P2-11, P2-14 | Approve, unmask, mark-missed work and are audited | |
| P2-16 | Scorer v2: bootstrap CIs, per-language tables, C-A and D-A deltas, report generator | Sahana | 2026-11-30 | todo | P1-12 | `make report SPLIT=dev` writes the full table | |
| P2-17 | Freeze pass marks and D thresholds (G2) | Sahana | 2026-11-30 | todo | P2-09, P2-16 | configs/thresholds.yaml committed; G2 marked passed by a human | |
| P2-18 | End-to-end demo on one letter | Sahana | 2026-11-30 | todo | P2-14 | Shown to Suraj, recorded | |

## Phase 3: Test and write-up (1 to 4 Dec)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P3-01 | G3: single test-split run for A, B, C, D | Sahana | 2026-12-01 | todo | P2-17 | Results saved to runs table and docs/results/ | |
| P3-02 | Round-trip utility on 200 dev letters + 50 human-scored | Sahana | 2026-12-03 | todo | P2-13 | Utility table written | Suraj helps with scoring |
| P3-03 | Robustness: perturbation sets, long threads, adversarial probes | Suraj | 2026-12-02 | todo | P2-09 | Recall-drop table | |
| P3-04 | Latency, throughput, memory benchmarks (CPU, GPU if available) | Suraj | 2026-12-02 | todo | P2-09 | Table with hardware stated | |
| P3-05 | Privacy run: outbound capture, canary scan, log scan | Sahana | 2026-12-02 | todo | P2-13 | "canary values observed outbound: 0" | |
| P3-06 | Review-layer curve (held share vs leak rate) | Sahana | 2026-12-02 | todo | P2-11, P2-16 | Curve in report | |
| P3-07 | Time a real review of 20 letters | Sahana | 2026-12-03 | todo | P2-15 | Minutes-per-letter recorded | |
| P3-08 | Project document in the mandatory 13-section structure, with brand applied | Sahana | 2026-12-04 | todo | P3-01 | All 13 sections filled, measured vs expected separated, reviewed by Suraj | Follow docs/reference formats |
| P3-11 | Model documentation for the NER model and Qwen3.5-4B (version, use cases, capabilities, why a better fit, evidence, infra/cost, 2-3 application ideas) | Suraj | 2026-12-03 | todo | P3-01 | Section ready for the project document | Follow docs/reference/model-benchmark |
| P3-12 | Failure examples gallery (missed and wrong spans, with letters) | Suraj | 2026-12-03 | todo | P3-01, P3-03 | docs/results/failures.md | |
| P3-13 | Deploy phase: confirm with the leads; if needed deploy, verify access/config, write stop and roll-back steps; else mark N/A | Suraj | 2026-12-03 | todo | D9 | Decision recorded and steps documented | |
| P3-14 | Short findings summary for content development | Sahana | 2026-12-04 | todo | P3-08 | docs/findings_summary.md, one page | |
| P3-15 | Technical review with the leads; a lead reproduces results from a fresh clone; Prajakta confirms completion | Sahana | 2026-12-04 | todo | P3-08, P3-09 | Acceptance recorded in decision log | Both present |
| P3-16 | Stop unused resources (containers, Ollama, API keys) | Suraj | 2026-12-04 | todo | P3-15 | Nothing left running; keys revoked or rotated | |
| P3-09 | Final dataset card, README with setup steps, one-command eval, pinned deps, editable architecture diagram | Suraj | 2026-12-03 | todo | P3-01 | Fresh clone reproduces the dev table | |
| P3-10 | Demo rehearsal and hand-over to Siddhant | Sahana | 2026-12-04 | todo | P3-08 | Demo given | Both present |

---

## Decision log

Anything that changes a rule, contract, pass mark, model choice or scope goes here.

| Date | Who | Decision | Why |
|---|---|---|---|
| 2026-11-22 | Sahana, Suraj | Plan written; four systems A to D; Postgres vault; Gemini free tier with synthetic data; gated restore; whole-letter review layer | See docs/reference/poc-approval/POC_Plan_PII_Redaction.docx |
| 2026-11-23 | Sahana | Team is Sahana and Suraj; leads are Prajakta and Siddhant only | Confirmed by Sahana |

---

## Blockers and risks this week

| Date | Item | Owner | Status |
|---|---|---|---|
| 2026-11-23 | Waiting on Siddhant for D1 to D8; we start on our proposals if no reply by 24 Nov morning | Sahana | open |

---

## Changelog

Newest at the bottom. Format: `YYYY-MM-DD · Name · ID · what changed`

- 2026-11-22 · Sahana · P0-01 · Plan doc sent to Siddhant
- 2026-11-23 · Sahana · - · CLAUDE.md, TRACKER.md and status script added
- 2026-11-23 · Sahana · P0-08 · Reference docs in place (4 folders, 11.9 MB); docs/reference allow-list and Claude files added to .gitignore; repo initialised, first commit
