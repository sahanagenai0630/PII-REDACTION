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
| G0 | 2026-11-24 | Plan sent, open items confirmed, project explained back to the leads with sample input/output, design agreed with the leads | waiting | Plan sent 22 Nov, awaiting the leads' replies. This definition (24 Nov) is authoritative; the plan doc's 23 Nov G0 is historical |
| G1 | 2026-11-26 | Dataset v1 frozen, test split written, hash committed | todo | Ready for a human to mark: 2,000 letters, test hash efe84a67… committed (26 Nov) |
| G2 | 2026-11-30 | Pass marks and D thresholds frozen, end-to-end demo works | todo | |
| G3 | 2026-12-01 | One run on the test split, no tuning after | todo | Test split run once on 26 Nov for A, B, C, before pass marks were frozen (G2); a human decides whether it counts |
| HANDOVER | 2026-12-04 | Project document (13 sections + model docs), demo, technical review with the leads, a lead reproduces results, Prajakta confirms completion | todo | |

---

## Decisions waiting on the leads

D1 to D8 come from section 11 of the dev spec; D9 to D11 we added. Approvals go to both leads, Prajakta and Siddhant, who also act as the DPO persona for pass marks. Status: `proposed` → `confirmed` or `changed`.

| # | Decision | Our proposal | Status | Notes |
|---|---|---|---|---|
| D1 | Must-mask entity list | All government and bank IDs, phone, email, card, account/policy/claim no. incl. partial ones ("account ending 4521"), DOB, names, addresses; shape-matched IDs masked even if the checksum fails; VAT_ID as stretch (CLAUDE.md 6.2, 7.1) | proposed | Partial IDs, shape rule and VAT_ID added 23 Nov |
| D2 | Languages | EN, HI, Hinglish core; DE, FR, ES for the EU | proposed | NL deferred, can be added later |
| D3 | Pass marks | CLAUDE.md section 9 table incl. overall precision floor ≥ 85% (micro, must-mask types), frozen at G2; leads sign off as DPO persona | proposed | Overall floor added 23 Nov; 26 Nov question: do the recall marks apply to strict span recall or character recall? The report shows both until decided |
| D4 | External LLM | Gemini free tier, synthetic data only, swappable; labelled `baseline_unredacted` eval mode for the round-trip comparison (synthetic only, no canary letters, reported separately) | proposed | Baseline mode added 23 Nov |
| D5 | Hardware | CPU-only design; GPU column if available | proposed | Suraj to confirm his machine specs |
| D6 | Team | Owners Sahana + Suraj; leads Prajakta and Siddhant | confirmed | |
| D7 | Human review in demo | Optional whole-letter review layer, measured separately | proposed | |
| D8 | Case study | Report built to feed the template; results only after G3 | proposed | |
| D9 | Deploy phase | Not needed beyond one workstation (tick N/A), unless the leads name an environment | proposed | Playbook phase 7 |
| D10 | What does "Cross-tag: EDGE" in the brief mean? | Question for the leads (poc-brief.md line 11) | proposed | Question for the leads, non-blocking |
| D11 | Which source is [S30] in the brief? | Question for the leads (poc-brief.md lines 9-10); our plan cites law-firm notes on the DPDP Rules | proposed | Question for the leads, non-blocking |
| D12 | Licence policy for dependencies | Allow MPL 2.0 for libraries we use unmodified, in addition to Apache 2.0, MIT and BSD (PSF and other permissive licences likewise). MPL obligations apply only to changes in the library's own files | proposed | Raised 26 Nov. Already needed: certifi (CA list behind every HTTPS call, incl. Gemini; via httpx) and pathspec (via mypy, dev only). Would also allow Hypothesis (test only), which CLAUDE.md 7.1 asks for and Suraj deferred on licence grounds |

---

## Phase 0: Plan and design (22 to 24 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P0-01 | Write plan doc and send to Siddhant | Sahana | 2026-11-22 | done | | Doc sent | Sent 22 Nov with Suraj's review |
| P0-02 | Get the leads' answers on D1 to D9 (D10, D11 non-blocking) | Sahana | 2026-11-23 | doing | P0-01 | All decisions `confirmed` or `changed` | Approvals go to Prajakta and Siddhant |
| P0-03 | Repo skeleton: uv project, ruff, pytest, Makefile, docker-compose with core (internal) and edge networks, .env.example, CI | Suraj | 2026-11-24 | done |  | `make setup test lint up` all work on a clean clone | Verified 88 tests, Ruff checks, and healthy Postgres startup; Hypothesis deferred per licence restriction; Note from Sahana 23 Nov: contracts/ and tests/contract/ exist with no pyproject yet; please include them (deps: pydantic, pytest, hypothesis; ruff line length 120 used so far); Note from Sahana 25 Nov: api/ needs fastapi, uvicorn, httpx; eval/ needs numpy and nervaluate==1.2.1 (see eval/REQUIREMENTS.txt); ruff known-first-party: api, contracts, eval; Note from Sahana 26 Nov: merged into sahana; added fastapi, uvicorn, httpx, numpy, nervaluate==1.2.1 and mypy to pyproject (lock regenerated), mypy --strict in make lint, make status target; clean Python 3.11 env from the lock: 188 tests, ruff, mypy pass. MPL 2.0 indirect deps (certifi, pathspec) go to the leads as D12 |
| P0-04 | Shared contracts as code: Span, entity enum, dataset record, API models (Pydantic) + docs/contracts.md | Sahana | 2026-11-24 | doing |  | Both agree; contract tests import them | Built 23 Nov: contracts/ + docs/contracts.md, 66 contract tests pass (system Python 3.12 until P0-03); waiting for Suraj's review; 25 Nov: RedactedSpan (span + placeholder) proposed for API responses, now 73 contract tests; also needs Suraj's agreement |
| P0-05 | Confirm hardware and access (CPU, RAM, GPU, Docker, Gemini API key); ask the leads for anything missing | Suraj | 2026-11-24 | done |  | Specs in D5 notes; key in .env.secrets | 26 Nov (Suraj): CPU-only: Intel i7-8665U, 8 threads, 14 GB RAM, no GPU. Gemini key added 26 Nov but free tier hit 429/503; local LLM used instead |
| P0-06 | Explain the project back to the leads with a sample input and expected output | Sahana | 2026-11-24 | doing | P0-01 | Leads agree understanding is right | docs/explain_back.md drafted 23 Nov (PAN, Aadhaar, partial account no., phone, Hinglish line); done once the leads have seen it; Suraj joins; 25 Nov: the leads have seen it; waiting for their confirmation; 26 Nov (Suraj): docs/explain_back.md updated 26 Nov with real output from the build |
| P0-07 | Design review with the leads: approach, components, data flow, alternatives | Sahana | 2026-11-24 | doing | P0-06 | Design agreed, notes in decision log | Suraj joins; docs/design_review.md prepared 25 Nov (design, alternatives, scope additions, risks) for the review with the leads |
| P0-08 | Add reference docs to docs/reference/ (org brief, brand, POC approval, model benchmark) | Sahana | 2026-11-23 | done | | All four folders filled | org brief = poc-brief.md (Prajakta's assignment) + dev spec; approval = our plan doc; benchmark = case study docx/pdf + images (video removed); allow-list in .gitignore |

## Phase 1: Foundations (24 to 26 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P1-01 | idformats India: PAN, Aadhaar (Verhoeff), IFSC, PHONE_IN, UPI, CARD (Luhn), EMAIL | Suraj | 2026-11-24 | done | P0-03 | Generators + validators + property tests pass | Implemented in idformats/india.py; 103 tests pass, pending review/merge; 26 Nov (Suraj): Used by the generator and rules; tests pass |
| P1-02 | idformats EU: IBAN (mod-97), DE_TAXID, FR_NIR, ES_DNI/NIE, PHONE_EU | Sahana | 2026-11-25 | done | P0-03 | Test vectors + property tests pass | Moved from Suraj to Sahana 26 Nov so Suraj can focus on the dataset. idformats/eu.py: IBAN (mod-97, length table; FR RIB key and ES control digits in generated BBANs), DE_TAXID (MOD 11,10 and digit-repetition rule checked against the ELSTER spec, Stand 02.09.2026, incl. its 5 example IdNr), FR_NIR (key, 2A/2B), ES_DNI/NIE, PHONE_EU (DE/FR/ES); shape functions separate from checks; 52 tests (seeded property loops: every generated ID validates, every single-digit change fails, split by space/hyphen/line break) - Hypothesis waits on D12; 26 Nov (Suraj): idformats/eu.py: IBAN mod-97, DE tax ID ISO 7064, FR NIR key, ES DNI/NIE mod-23, phones; tests pass |
| P1-03 | Invented ACCOUNT/POLICY/CLAIM formats documented in idformats/internal.py | Suraj | 2026-11-24 | done | P0-03 | Formats + generator + docstring | 26 Nov (Suraj): idformats/internal.py: POL-IN-…, HLT/2023/…, VS-…-DE; CLM-…, CL+10 digits; partial account tails |
| P1-04 | Letter templates per doc type and language, incl. hard-case variants | Suraj | 2026-11-25 | done | P0-04 | 7 doc types x 6 languages, slots only, incl. partial-ID slots ("account ending", "a/c XX", "card ending") | Partial-ID slots added 23 Nov (Sahana); 26 Nov (Suraj): datagen/templates.py (main) + datagen/templates_test.py (sealed test-only wording); 7 doc types x 6 languages, partial-ID slots |
| P1-05 | Gemini paraphrase step that keeps slots intact | Suraj | 2026-11-25 | cut | P1-04 | Slot-survival check passes on every output | Synthetic only; 26 Nov (Suraj): Replaced by sealed test-only templates to measure unseen wording; Gemini free tier unreliable (429/503) |
| P1-06 | Slot filling with offsets, perturbations, multi-letter groups, canaries | Suraj | 2026-11-26 | done | P1-01, P1-02, P1-05 | 1,500 letters; offsets verified by re-slicing | Note from Sahana 26 Nov: Suraj confirmed dataset v1 by end of day 26 Nov; 26 Nov (Suraj): 2,000 letters (seed 42), offsets exact by construction, 35% hard cases, ~2% canary flags |
| P1-07 | Template-level 60/20/20 split, test hash committed, generated-data leak check | Suraj | 2026-11-26 | done | P1-06 | G1 ready | Note from Sahana 25 Nov: please also write data/splits/manifest.json with the test split's counts (letters per language, entities per type) when writing test.jsonl, so the dataset card can report them without opening the test file; 26 Nov (Suraj): Template-level split: test from sealed pools only; data/splits/test.sha256 efe84a67…; docs/dataset_card.md; 26 Nov (note from Sahana): leak check now eval/data_check.py: 0 unlabelled validated IDs in train+dev after the rules fix |
| P1-08 | Rules detector (system A) incl. split-ID handling, Hinglish and DOB cues, shape-only masking (`validated: false`) and partial IDs | Suraj | 2026-11-26 | done | P1-01, P1-02 | System A scored on dev; unit test masks the brief's `ABCDE1234F` as PAN | Shape rule and partial IDs added 23 Nov (Sahana); 26 Nov (Suraj): pipeline/rules.py; masks ABCDE1234F as PAN on shape (test); dev 99.1% / test 68.7% masked recall; 26 Nov (note from Sahana): fixed: OD+12-digit order numbers masked as Aadhaar (word boundary), non-ID cues in 6 languages, Devanagari digits, tax IDs breaking only the repetition rule |
| P1-09 | Model bake-off (GLiNER2-PII vs OpenMed) on 200 dev letters | Suraj | 2026-11-26 | done | P1-06 | Choice + numbers in decision log | 26 Nov (Suraj): Single model, no bake-off: urchade/gliner_multi_pii-v1 (Apache-2.0, CPU). Dev 89.8% / test 87.9% masked recall alone |
| P1-10 | Decide on Hinglish fine-tune | Suraj | 2026-11-26 | done | P1-09 | Yes/no recorded with Hinglish NAME recall | 26 Nov (Suraj): No fine-tune for this POC. Test Hinglish NAME recall (C) 92.3%, Hindi Devanagari 51.1%; fine-tune recommended as next step |
| P1-11 | FastAPI gateway skeleton: 4 endpoints on a stub pipeline, roles, error format | Sahana | 2026-11-25 | done | P0-04 | Contract tests pass | 25 Nov: api/ (redact, restore, roundtrip, health) on a stub pipeline labelled as such in /health; roles via X-API-Key (403 without restore role, 401 unknown key); one error shape that never echoes input; safe_log allow-list; 35 contract tests pass, ruff and mypy --strict clean. Proposed RedactedSpan.placeholder awaits Suraj's agreement; 26 Nov (Suraj): Built by Suraj 26 Nov as app/main.py (/api/redact, /api/restore, /api/roundtrip, /api/health); no roles |
| P1-12 | Scorer v1: strict, lenient, char recall, doc leak, false-masking; test-split guard | Sahana | 2026-11-26 | done | P0-04 | System A dev numbers reproduced by one command | 25 Nov: eval/score.py + eval/guard.py built (strict, lenient, char recall, doc leak, false-masking, shape-only; per type x language with n and low-confidence flag; test split refused in three layers); nervaluate 1.2.1 used as a cross-check only; 32 tests pass. Done-when needs system A and dev data (Suraj); 26 Nov (Suraj): Built by Suraj 26 Nov as evaluation/run.py (masked/typed/strict/char recall, precision, leak rate); 26 Nov (Sahana): eval/score.py + guard; evaluation/run.py also goes through the guard |
| P1-13 | UI skeleton (Vite + React + TS) calling /redact, highlighter with Array.from offsets | Sahana | 2026-11-26 | done | P1-11 | Spans highlight correctly on a Devanagari letter | 23 Nov: ui/ built in preview mode (explain-back sample, labelled as expected output, not live); Devanagari + emoji highlight test passes (8 UI tests). Still to do: call /redact once P1-11 exists. Live mode needs each span's placeholder in the redact response: contract proposal to agree with Suraj; 25 Nov: live mode through the gateway (/roundtrip) next to the preview, labelled as stub output; restore key added by the Vite dev server, never in the browser; 13 UI tests pass incl. Devanagari and emoji offsets, build clean; 26 Nov (Suraj): Demo rebuilt by Suraj 26 Nov as a single page in app/static/ (live); ui/ React prototype left unchanged |
| P1-14 | Label review of 200 letters, label error rate | Sahana | 2026-11-26 | doing | P1-06 | Rate recorded; fixes sent to Suraj before G1 | 25 Nov: tool ready (python -m eval.label_review sample / score; bootstrap CI over letters; refuses test). Blocked on dataset v1 (P1-06); 26 Nov: unblocked (dataset v1 merged); 200-letter sheet generated in data/scratch/label_review/, ready to hand-check |
| P1-15 | Dataset card draft | Sahana | 2026-11-26 | done | P1-07 | docs/dataset_card.md with counts per type and language | 25 Nov: docs/dataset_card.md drafted (design, planned mix, splits, limitations); counts from python -m eval.dataset_stats once the dataset exists; 26 Nov (Suraj): Draft by Suraj 26 Nov: docs/dataset_card.md; 26 Nov (Sahana): Suraj's card merged with intended use, label quality, limitations; known label defect (5 tax IDs) recorded |

## Phase 2: Pipeline (27 to 30 Nov)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P2-01 | Normaliser with offset map and language/script tagging | Suraj | 2026-11-27 | done | P0-04 | Round-trip offset tests pass incl. zero-width and NFKC cases | 26 Nov (Suraj): pipeline/normalise.py with offset map; per-sentence language tagging not built (letter-level guess only) |
| P2-02 | System B wired, with language routing if needed | Suraj | 2026-11-27 | done | P1-09, P2-01 | B scored on dev | Models offline at runtime; 26 Nov (Suraj): pipeline/model.py; label->type mapping by language; HF_HUB_OFFLINE=1 at runtime |
| P2-03 | Hinglish fine-tune on train split (only if P1-10 says yes) | Suraj | 2026-11-28 | cut | P1-10 | Dev Hinglish NAME recall before vs after recorded | 26 Nov (Suraj): See P1-10 |
| P2-04 | Merger (system C) | Suraj | 2026-11-28 | done | P1-08, P2-02 | C scored on dev | 26 Nov (Suraj): pipeline/detect.py; test 93.4% masked recall, 96.5% precision |
| P2-05 | Tokeniser: request-scoped placeholders using the label map (`[PHONE_1]`, `[ACCT_1]`), group numbering, HMAC same-value mapping | Suraj | 2026-11-28 | done | P2-04 | No collisions on the 100 multi-letter groups | Label map added 23 Nov (CLAUDE.md 6.2); 26 Nov (Suraj): pipeline/tokenise.py: label map, same value same token (canonicalised); no HMAC, no group_id |
| P2-06 | Vault: Postgres schema, AES-256-GCM, HMAC, 24h expiry job, DB roles | Suraj | 2026-11-28 | done | P0-03 | Plaintext never in DB; expiry test passes | Note from Sahana 26 Nov: agreed Suraj keeps the backend (pipeline, vault, proxy); 26 Nov (Suraj): Simplified: in-memory AES-256-GCM per request, 24 h TTL (pipeline/vault.py). No Postgres, HMAC or DB roles |
| P2-07 | Restorer: tolerant matching on the short placeholder labels, invented/ambiguous flags | Suraj | 2026-11-29 | done | P2-05, P2-06 | Variant-token tests pass | 26 Nov (Suraj): Tolerant matching, invented flags; ambiguous list not built |
| P2-08 | LLM proxy: Gemini + stub, egress guard, SYNTHETIC_ONLY check, `baseline_unredacted` eval mode | Suraj | 2026-11-27 | done | P0-03 | Planted-PAN payload blocked; refuses to start without flag; baseline mode refused without SYNTHETIC_ONLY or outside eval runs, tags `X-Run-Mode: baseline`, logs separately, still blocks canaries | Baseline mode added 23 Nov (Sahana); 26 Nov (Suraj): pipeline/llm.py: auto local-first (Ollama qwen3.5:4b > llama.cpp > stub), Gemini opt-in, egress guard blocks planted PAN (test). No SYNTHETIC_ONLY check, no baseline mode |
| P2-09 | Escalation (system D): Qwen3.5-4B via Ollama, JSON schema, fail-closed, thresholds tuned on dev | Suraj | 2026-11-29 | todo | P2-04 | D scored on dev; share of spans escalated recorded | 26 Nov (Suraj): Not built. Qwen3.5-4B already runs locally for the round trip; 26 Nov (note from Sahana): built pipeline/escalate.py (Ollama qwen3.5, JSON schema, fail closed, can only unmask) + tests; please review |
| P2-10 | Network isolation test in CI | Suraj | 2026-11-29 | todo | P0-03 | Detector cannot reach the internet, test proves it | 26 Nov (Suraj): Not built |
| P2-11 | Hold logic and leftover scan (incl. PAN-shaped strings, Verhoeff-failing 12 digits and Luhn-failing card shapes without a cue) | Suraj | 2026-11-30 | todo | P2-04 | Held letters carry reasons | 26 Nov (Suraj): Not built; egress guard covers part of the leftover scan; 26 Nov (note from Sahana): built pipeline/hold.py (band, leftover scan, Hinglish, checksum-failed shapes) for the review screen; please review |
| P2-12 | Restore role check and restore/review audit tables | Sahana | 2026-11-28 | done | P1-11, P2-06 | Restore without role returns 403; audit rows written | 25 Nov: role check done in the gateway (403 without restore role, tested) and a restore audit row per call (in memory for now); Postgres restore_audit and review_audit wait for the vault (P2-06); 26 Nov (Sahana): restore role (403 without), restore and review audit rows (in memory, never values); tests on the real pipeline |
| P2-13 | /roundtrip end to end (stub and Gemini) | Sahana | 2026-11-29 | done | P2-07, P2-08 | One letter completes with both | 26 Nov (Suraj): Works end to end with local Ollama qwen3.5:4b and stub (Suraj, 26 Nov); 26 Nov (Sahana): /roundtrip on the real pipeline + local Ollama qwen3.5:2b; 10 masked, 0 out, 5 restored on the claim sample |
| P2-14 | UI: four panels, entity table with confidence column, confidence on hover, A/B/C/D switch, brand styling | Sahana | 2026-11-29 | done | P1-13, P2-13 | Demo flow works on 3 sample letters | Started early in preview: four panels around the network boundary, boundary check, hover tracing, A to D switch, entity table with confidence, brand styling; 26 Nov (Suraj): Four panels, entity table with confidence, A/B/C switch in app/static/ (Suraj, 26 Nov); 26 Nov (Sahana): product UI in ui/ on the live gateway: animated pipeline, 4 linked panels, roles, entity table, results, how it works; headless Chrome walkthrough with no console errors; 30 Nov: redesigned after the review with Siddhant: product shell with sidebar, 3-step Redact, Results led by goal and findings, filters on the breakdown, role switch and jargon removed |
| P2-15 | UI: review screen for held letters | Sahana | 2026-11-30 | done | P2-11, P2-14 | Approve, unmask, mark-missed work and are audited | 26 Nov (Sahana): review queue: unmask, mark missed, approve and send, reject; audited without values |
| P2-16 | Scorer v2: bootstrap CIs, per-language tables, C-A and D-A deltas, report generator | Sahana | 2026-11-30 | done | P1-12 | `make report SPLIT=dev` writes the full table | 26 Nov: eval/bootstrap.py (letter-level bootstrap, 1,000 resamples, fixed seed; paired C-A and D-A deltas) and eval/report.py (recall strict/lenient/char and precision by type x language x system with 95% CI and n, low-confidence mark, pass-mark groups vs PROPOSED marks on strict and char recall, leak and false-masking, shape-only); make report SPLIT=dev; 20 tests, dev-sized run ~2 s. Done-when needs dev predictions (systems from Suraj); 26 Nov (Suraj): Bootstrap CIs and per-language tables in evaluation/run.py; C-A delta CI not computed; 26 Nov (Sahana): make report SPLIT=dev writes docs/results/dev/report.*; C-A NAME +1.7 pts strict (CI 0.6 to 2.9) |
| P2-17 | Freeze pass marks and D thresholds (G2) | Sahana | 2026-11-30 | doing | P2-09, P2-16 | configs/thresholds.yaml committed; G2 marked passed by a human | 30 Nov: configs/thresholds.yaml written (pass marks, proposed recall basis = character, precision basis = lenient, all thresholds); status proposed; needs the leads' sign-off and a human to mark G2 |
| P2-18 | End-to-end demo on one letter | Sahana | 2026-11-30 | todo | P2-14 | Shown to Suraj, recorded | |
| P2-19 | System B-LLM: Qwen3.5-4B extracts all entities from the full letter, JSON schema, fail-closed, configs/system_BLLM.yaml | Suraj | 2026-11-30 | cut | P2-09 | B-LLM scored on dev | stretch, if time allows (spec §3 item 4); 26 Nov: Not built |
| P2-20 | Format-preserving tokeniser option (config flag, off by default) | Suraj | 2026-11-30 | cut | P2-05 | Flag works; off by default; compared once in P3-02 | stretch; 26 Nov: Not built |

## Phase 3: Test and write-up (1 to 4 Dec)

| ID | Task | Owner | Due | Status | Depends | Done when | Notes |
|---|---|---|---|---|---|---|---|
| P3-01 | G3: single test-split run for A, B, C, D | Sahana | 2026-12-01 | todo | P2-17 | Results saved to runs table and docs/results/ | 26 Nov: Test split run once on 26 Nov for A, B, C: docs/results/test_results.md (needs a human to accept as G3) |
| P3-02 | Round-trip utility on 200 dev letters + 50 human-scored: original via `baseline_unredacted` vs redacted path; format-preserving compared once if P2-20 built | Sahana | 2026-12-03 | doing | P2-13, P2-08 | Utility table written; baseline traffic reported separately; no canary letters in the baseline set | Suraj helps with scoring; 30 Nov: eval/roundtrip.py built (baseline mode vs masked path, same local Qwen); running on dev; human/LLM-judge scoring not yet done; 30 Nov: run on 40 dev letters with local qwen3.5:2b: same request type 90%, personal details kept 71%, 0 real values seen by the AI, 5 made-up placeholders flagged; human rating sheet in data/scratch/roundtrip/ (20 pairs) still to score |
| P3-03 | Robustness: perturbation sets (incl. spelled-out digits in English and Hindi number words, script mixing), long threads, adversarial probes | Suraj | 2026-12-02 | todo | P2-09 | Recall-drop table | 26 Nov: Hard-case recall reported (C 92.8%); perturbation sets not built; 30 Nov (note from Sahana): built eval/robustness.py and ran it on 150 dev letters: hybrid keeps 96% under lower case (rules 63%), 99% with typos, 100% Devanagari digits, 99.8% long threads; weak on IDs split by separators (61%), scanning errors (56%), phone numbers in words (11%); please review |
| P3-04 | Latency, throughput, memory benchmarks (CPU, GPU if available) | Suraj | 2026-12-02 | done | P2-09 | Table with hardware stated | 26 Nov: Latency per letter in docs/results (CPU): A 1 ms, B/C ~470 ms; LLM 21-65 s per reply; 30 Nov (note from Sahana): built eval/benchmark.py: hybrid median 535 ms, slowest 5% 930 ms, rules 1 ms; peak memory 2.3 GB; detector 1.1 GB, local AI 2.5 GB; CPU only; please review |
| P3-05 | Privacy run: outbound capture on the redacted path, canary scan, log scan; baseline traffic reported on its own line | Sahana | 2026-12-02 | done | P2-13 | "canary values observed outbound: 0" on the redacted path | Baseline traffic never counted as a leak; 26 Nov (Sahana): eval/privacy_run.py on dev, every gold value as a canary, real hold + outbound check; see docs/results/dev/privacy_run.md |
| P3-06 | Review-layer curve (held share vs leak rate) | Sahana | 2026-12-02 | done | P2-11, P2-16 | Curve in report | 26 Nov (Sahana): eval/review_curve.py; band 0.50-0.70 holds 42.7% (C) with the same leaks caught as 0.85 (50.5%) |
| P3-07 | Time a real review of 20 letters | Sahana | 2026-12-03 | todo | P2-15 | Minutes-per-letter recorded | |
| P3-08 | Project document in the mandatory 13-section structure, with brand applied | Sahana | 2026-12-04 | todo | P3-01 | All 13 sections filled, measured vs expected separated, mandatory statements included (CLAUDE.md §0: tokens still personal data under GDPR, vault not a compliance claim, indirect identifiers out of scope, synthetic only, drift), reviewed by Suraj | Follow docs/reference formats |
| P3-11 | Model documentation for the NER model and Qwen3.5-4B (version, use cases, capabilities, why a better fit, evidence, infra/cost, 2-3 application ideas) | Suraj | 2026-12-03 | doing | P3-01 | Section ready for the project document | Follow docs/reference/model-benchmark; 26 Nov: Model notes in README and docs/findings.md (GLiNER, Qwen3.5-4B bake-off); full model doc section still to write |
| P3-12 | Failure examples gallery (missed and wrong spans, with letters) | Suraj | 2026-12-03 | doing | P3-01, P3-03 | docs/results/failures.md | 26 Nov: Typical misses in docs/findings.md and the UI Evaluation tab; full gallery still to write |
| P3-13 | Deploy phase: confirm with the leads; if needed deploy, verify access/config, write stop and roll-back steps; else mark N/A | Suraj | 2026-12-03 | todo | D9 | Decision recorded and steps documented | |
| P3-14 | Short findings summary for content development | Sahana | 2026-12-04 | todo | P3-08 | docs/findings_summary.md, one page, with the CLAUDE.md §0 mandatory statements | 26 Nov: Draft by Suraj 26 Nov: docs/findings.md |
| P3-15 | Technical review with the leads; a lead reproduces results from a fresh clone; Prajakta confirms completion | Sahana | 2026-12-04 | todo | P3-08, P3-09 | Acceptance recorded in decision log | Both present |
| P3-16 | Stop unused resources (containers, Ollama, API keys) | Suraj | 2026-12-04 | todo | P3-15 | Nothing left running; keys revoked or rotated | |
| P3-09 | README with setup steps, one-command eval, pinned deps, LICENSES.md, editable architecture diagram | Suraj | 2026-12-03 | done | P3-01 | Fresh clone reproduces the dev table; LICENSES.md lists the licence of every model, dataset library and key dependency | Dataset card moved to Sahana (P3-17) 23 Nov; 26 Nov: README rewritten 26 Nov; LICENSES.md; docs/architecture/arch.svg redrawn as built |
| P3-17 | Final dataset card | Sahana | 2026-12-03 | todo | P1-15, P3-01 | docs/dataset_card.md final: counts per type and language, label error rate, known gaps, "not representative of real traffic" | 26 Nov: Draft by Suraj 26 Nov: docs/dataset_card.md |
| P3-10 | Demo rehearsal and hand-over to Siddhant | Sahana | 2026-12-04 | todo | P3-08 | Demo given | Both present |

---

## Decision log

Anything that changes a rule, contract, pass mark, model choice or scope goes here.

| Date | Who | Decision | Why |
|---|---|---|---|
| 2026-11-22 | Sahana, Suraj | Plan written; four systems A to D; Postgres vault; Gemini free tier with synthetic data; gated restore; whole-letter review layer | See docs/reference/poc-approval/POC_Plan_PII_Redaction.docx |
| 2026-11-23 | Sahana | Team is Sahana and Suraj; leads are Prajakta and Siddhant only | Confirmed by Sahana |
| 2026-11-23 | Sahana | Proxy gets a labelled `baseline_unredacted` eval mode (SYNTHETIC_ONLY, eval runs only, `X-Run-Mode: baseline`, no canary letters, still blocks canaries, separate log); privacy run scores the redacted path only | Spec §6 needs original vs redacted through the same LLM; the egress guard would block the original (gap check #1) |
| 2026-11-23 | Sahana | Shape-matched IDs are masked even when the checksum fails (`validated: false`): PAN shape always; Aadhaar and card shapes with a cue, else held; PAN shapes added to the leftover scan; Span gains `validated` | Fail closed; the brief's example PAN ABCDE1234F fails the holder-type check (gap check #2) |
| 2026-11-23 | Sahana | Partial account and card numbers ("account ending 4521", "a/c XX4521", "card ending 1234") are must-mask as ACCOUNT_NO / CARD | The brief masks "account ending 4521" as [ACCT_1] (gap check #3) |
| 2026-11-23 | Sahana | Placeholders use short labels (PHONE, ACCT, POLICY, CLAIM, TAXID, NIR, DNI); internal entity types unchanged; map in CLAUDE.md 6.2. Supersedes the plan doc's [ACCOUNT_1] / [PHONE_1] example and CLAUDE.md's [PHONE_IN_1] | Match the brief's style (gap check #4) |
| 2026-11-23 | Sahana | Stretch system B-LLM (Qwen3.5-4B extracts all entities, fail-closed), P2-19 | Spec §3 item 4 asks for a small-LLM arm if time allows (gap check #5) |
| 2026-11-23 | Sahana | G0 is defined only by CLAUDE.md §10 and this tracker (Tue 24 Nov); the plan doc's timeline is historical | Two G0 definitions (gap check #6) |
| 2026-11-23 | Sahana | Approvals go to both leads; the leads act as the DPO persona for pass marks | Prajakta assigned the POC (brief line 3); spec §6 says the DPO persona decides (gap check #7) |
| 2026-11-23 | Sahana | Added: overall precision floor ≥ 85% (micro, must-mask types); VAT_ID as stretch; format-preserving tokeniser flag as stretch (P2-20); spelled-out digits and script-mixing perturbations; per-entity confidence in the UI; LICENSES.md; mandatory statements in the project document and findings | Spec §§3, 4, 6, 9 requirements not yet covered (gap check #8-14) |
| 2026-11-23 | Sahana | Dataset card owned by Sahana (P1-15, new P3-17); README by Suraj (P3-09); folder is proxy/; DOB cue list fixed; demo every other evening; poc-approval/ described as our submitted plan | Plan doc vs CLAUDE.md mismatches; CLAUDE.md wins |
| 2026-11-23 | Sahana | The scope additions above (partial IDs, shape rule, VAT_ID, B-LLM, format-preserving, baseline mode) are proposed to the leads at P0-07 | CLAUDE.md §0: no scope change without the leads' agreement |
| 2026-11-25 | Sahana | PROPOSED, pending Suraj: /redact and /roundtrip return RedactedSpan (Span + placeholder); Span itself unchanged. Documented in docs/contracts.md | The demo UI needs each span's placeholder to link highlights without guessing; guessing breaks when the same name appears twice |
| 2026-11-25 | Sahana | Gateway: no key = anonymous (may redact and run the round trip, never gets real values); unknown key = 401; /restore without the restore role = 403; /roundtrip on a held letter = 409 held_for_review, LLM not called | Hard rules 5 and 8: fail closed, restore is privileged |
| 2026-11-26 | Sahana | EU ID library (P1-02) moved from Suraj to Sahana | Suraj's dataset work is on the critical path and G1 has slipped; the EU library has a full spec and no dependency on the dataset |
| 2026-11-26 | Sahana | PROPOSED, pending the leads (D12): MPL 2.0 allowed for unmodified dependencies; certifi and pathspec committed on that basis | certifi cannot be avoided by any HTTPS client; pathspec is dev only. If the leads say no, mypy comes out and the HTTPS question goes back to them |
| 2026-11-25 | Sahana | Scorer: our own code is the source of truth; nervaluate 1.2.1 is a cross-check only (order-dependent for strict, one-to-one for lenient, needs 1% overlap). Gold ORG/LOCATION characters count as non-personal for false masking. Language breakdown uses the letter's lang field | nervaluate's matching differs from the CLAUDE.md section 9 definitions; each difference is pinned by a test |
| 2026-11-26 | Suraj | Build the whole POC in one pass on branch `suraj` (no task split); systems A, B, C; D and B-LLM not built | Leads asked for a complete, simple POC |
| 2026-11-26 | Suraj | Test split built only from sealed test-only templates (datagen/templates_test.py) instead of a Gemini paraphrase | Measures unseen wording; the rules scored 99% on their own templates |
| 2026-11-26 | Suraj | Detector model: urchade/gliner_multi_pii-v1 (no bake-off) | Multilingual, zero-shot PII labels, Apache-2.0, CPU 0.5 s/letter |
| 2026-11-26 | Suraj | LLM picked automatically, local first: Ollama qwen3.5:4b, then llama.cpp, then stub; Gemini opt-in only | Gemini free tier hit 429/503; qwen3.5:4b was the only local model that answered in the letter's language and as the bank |
| 2026-11-26 | Suraj | Vault simplified to in-memory AES-256-GCM with 24 h TTL; UI rebuilt as a single page in app/static/ | Keep the POC simple; Postgres and the React UI remain the planned design |
| 2026-11-26 | Sahana | PROPOSED, for G2: hold band 0.50-0.70 (was 0.50-0.85) from the dev review curve; same leaks caught, fewer letters held | Tuned on dev only; frozen at G2 |
| 2026-11-26 | Sahana | One gateway: api/ (contract endpoints, roles, audit, safe_log) runs Suraj's pipeline (DETECTOR_MODE=pipeline); product UI in ui/; app/ kept as make demo-lite | Avoid two gateways; keep the contract and hard rules 4 and 8 |
| 2026-11-26 | Sahana | System D built (local qwen3.5 via Ollama on the 0.50-0.85 band) so all four rows exist | Core comparison of the POC; Suraj to review |
| 2026-11-26 | Sahana | FOR THE LEADS: the test split was scored on 26 Nov before G2 (Suraj flagged it). Decide whether that run counts as G3 or is set aside | Hard rule 2 |
| 2026-11-30 | Sahana | Review with Siddhant: remove the case officer / viewer switch from the UI (restore permission stays enforced in the gateway), remove statistical jargon from screens, simplify the main page, lead Results with the goal and findings | Feedback in the 30 Nov review |
| 2026-11-30 | Sahana | PROPOSED, for G2: recall marks judged on character recall, precision floors on lenient precision (configs/thresholds.yaml) | Strict boundaries made the hybrid fail on spans that were fully masked; needs the leads' sign-off |
| 2026-11-30 | Sahana | Hybrid keeps a model-labelled ID (PAN, Aadhaar, card, IBAN, IFSC) only if it has that ID's shape | Dev: 25 ticket and transaction numbers labelled PAN (PAN precision 78%); tuned on dev before G2 |

---

## Blockers and risks this week

| Date | Item | Owner | Status |
|---|---|---|---|
| 2026-11-23 | Waiting on the leads for D1 to D9; we start on our proposals if no reply by 24 Nov morning | Sahana | open (building on our proposals since 24 Nov) |
| 2026-11-25 | Repo skeleton, ID libraries and hardware check (Suraj) a day overdue; dataset freeze G1 (26 Nov) at risk | Suraj | open (26 Nov: setup and India IDs done; EU IDs moved to Sahana and done; dataset promised by end of day) |

---

## Changelog

Newest at the bottom. Format: `YYYY-MM-DD · Name · ID · what changed`

- 2026-11-22 · Sahana · P0-01 · Plan doc sent to Siddhant
- 2026-11-23 · Sahana · - · CLAUDE.md, TRACKER.md and status script added
- 2026-11-23 · Sahana · P0-08 · Reference docs in place (4 folders, 11.9 MB); docs/reference allow-list and Claude files added to .gitignore; repo initialised, first commit
- 2026-11-23 · Sahana · P0-02 · Gap check against org brief and dev spec resolved: 10 decision log entries, D1/D3/D4 updated, D10/D11 added, decisions now go to both leads
- 2026-11-23 · Sahana · - · Tasks updated for the gap check: P1-04, P1-08, P2-05, P2-07, P2-08, P2-11, P2-14, P3-02, P3-03, P3-05, P3-08, P3-09, P3-14; new P2-19, P2-20 (Suraj, stretch), P3-17 (Sahana)
- 2026-11-23 · Sahana · P0-06 · docs/explain_back.md drafted (one page, sample letter through every stage); waiting for the leads to see it
- 2026-11-23 · Sahana · P0-04 · Shared contracts as code (contracts/: entities + label map, Span with validated, dataset record, API models) and docs/contracts.md; 66 tests pass, ruff and mypy --strict clean; waiting for Suraj's review
- 2026-11-23 · Sahana · P1-13 · Demo UI in preview mode (ui/, React + Vite + TS): network-boundary layout, boundary check, hover tracing across panels, A to D switch, entity table with confidence; 8 UI tests pass, build clean; checked at desktop and phone width
- 2026-11-25 · Sahana · P1-11 · Gateway skeleton on a stub pipeline: 4 endpoints, roles, error shape, safe_log; 35 contract tests pass
- 2026-11-25 · Sahana · P0-04 · Proposed RedactedSpan (span + placeholder) in API responses, pending Suraj; contract tests now 73
- 2026-11-25 · Sahana · P1-12 · Scorer v1 and test-split guard (eval/); 32 tests pass; waiting on system A and dev data for the one-command check
- 2026-11-25 · Sahana · P1-13 · Demo UI live mode through the gateway; 13 UI tests pass, build clean
- 2026-11-25 · Sahana · P1-14 · Label review tool (sample and score), 11 tests; blocked on dataset v1
- 2026-11-25 · Sahana · P1-15 · Dataset card drafted; dataset_stats command for the counts
- 2026-11-25 · Sahana · P0-07 · docs/design_review.md prepared for the review with the leads
- 2026-11-25 · Sahana · P2-12 · Restore role check and per-call audit row in the gateway (in memory until the vault exists)
- 2026-11-25 · Suraj · P0-03 · Added uv project, Make targets, CI, local environment setup, and isolated Postgres Compose service
- 2026-11-26 · Suraj · P1-01 · Added India ID generators, validators, and deterministic property checks
- 2026-11-26 · Sahana · P0-03 · Merged Suraj's setup and India ID library into sahana; added gateway and scorer libraries and mypy to the project, make status; 188 tests, ruff, mypy pass on clean Python 3.11
- 2026-11-26 · Sahana · P0-02 · D12 raised: MPL 2.0 licence policy (certifi, pathspec, Hypothesis) for the leads
- 2026-11-26 · Sahana · P2-16 · Scorer v2: letter bootstrap CIs, paired C-A/D-A deltas, pass-mark groups, report generator (make report); 20 tests, 208 in total
- 2026-11-26 · Sahana · P1-02 · EU ID library (IBAN, DE tax ID, FR NIR, ES DNI/NIE, EU phones), taken over from Suraj; 52 tests, 260 in total
- 2026-11-26 · Sahana · P1-06 · Suraj confirmed dataset v1 by end of day; Suraj keeps the backend
- 2026-11-26 · Suraj · - · Complete POC built end to end: EU/internal idformats, synthetic generator (2,000 letters, sealed test templates), rules (A), GLiNER model (B), hybrid (C), tokeniser/vault/restorer, Gemini adapter with egress guard, FastAPI + single-page UI, evaluation on dev and test (docs/results/)
- 2026-11-26 · Suraj · - · Local LLM provider: llama.cpp llama-server + Qwen3-1.7B Q4_K_M GGUF (default), Gemini kept as option with model fallbacks, provider switch in the UI; 7/7 demo letters round-tripped locally with no leaks
- 2026-11-26 · Suraj · - · LLM chosen automatically (local first): Ollama qwen3.5:4b default after a bake-off vs llama.cpp Qwen3-1.7B and qwen3.5:0.8b; dropdown removed (fixed duplicate-id bug causing 'invalid fields: provider'); Gemini opt-in only (free key hit 429/503); 7/7 demo letters round-tripped with no leaks
- 2026-11-26 · Suraj · P3-09 · Docs brought in line with the build: README rewritten; new docs/findings.md, docs/dataset_card.md, LICENSES.md; docs/explain_back.md with real output; docs/contracts.md as-built API; as-built section in docs/project_brief.md; docs/architecture/arch.svg redrawn; tracker rows and decision log updated
- 2026-11-26 · Sahana · - · Merged Suraj's build; one gateway on the real pipeline; edge-case fixes (digits, placeholder injection, invented labels, order numbers); hold logic, review queue, system D, privacy run, review curve; product UI; 331 Python + 5 UI tests
- 2026-11-26 · Sahana · P2-09/P3-05 · Dev, 4 systems: personal values outbound A 19, B 30, C 0, D 0 (partly visible C 2, D 4); held A 40%, B 60%, C 44%, D 34%; D confirmed 117 of 118 uncertain spans (1 unmasked, 0 failed closed), 4.8 s/letter vs 1.1 s for C
- 2026-11-26 · Sahana · P1-08 · Account cue now wins over phone, Aadhaar and card shapes, masking the whole number (fixed a partial leak caught in review); 342 tests pass
- 2026-11-26 · Sahana · P3-09 · README rewritten for the current build (four systems, privacy run, roles, review, product UI, Windows quick start, limitations)
- 2026-11-30 · Sahana · P2-14 · UI redesign after the review with Siddhant (sidebar shell, 3-step Redact, findings-first Results, breakdown filters); 2 bugs fixed (key race, phone overflow)
- 2026-11-30 · Sahana · P2-17/P3-02 · configs/thresholds.yaml for sign-off; round-trip study tool; hybrid ID-shape fix for false PAN labels
- 2026-11-30 · Sahana · P2-16/P3-02/P3-03/P3-04 · F1 in the report; round-trip study run; robustness and speed tables; Results page shows answer quality, speed and messier letters; hybrid PAN precision 78% -> 100%
- 2026-11-30 · Sahana · P2-14 · Ideas from Suraj's 29 Nov results page added in our design: best value per column highlighted, "Where the hybrid is weakest" card computed from results, Hindi card's other-language figure now computed; each safeguard names the tests that prove it (109 pass). Test-split switch left out pending the leads' G3 decision
