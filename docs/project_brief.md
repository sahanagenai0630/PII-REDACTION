# Project brief: PII redaction before LLM

Copy of the team working brief as of 23 Nov 2026, shared with Suraj. The rules, contracts, ID formats and pass marks here apply to everyone on the project.

---


This file is the working brief for anyone (human or Claude) building this POC. Read it fully at the start of every session. The full plan with reasoning is in `docs/reference/poc-approval/POC_Plan_PII_Redaction.docx` (it is also our POC approval document). If this file and the plan disagree, this file wins, and you should flag the mismatch to the human.

### Who's who

| Person | Role on this POC |
|---|---|
| **Sahana Ganeshvel** | Project owner (junior developer). API, UI, evaluation, documents |
| **Suraj Surve** | Project owner (junior developer). Data, detection pipeline, vault, proxy, infra setup |
| **Prajakta** | Lead. Assigned the POC, tracks progress, confirms completion |
| **Siddhant** | Lead. Reviews the plan, design, daily progress and results |

That's the whole team. "The leads" below means Prajakta and Siddhant. Don't route anything to anyone else.

Work type: **POC**. Objective, deliverables and due dates are in section 10 and `TRACKER.md`.

---

## As built: status on 26 Nov 2026 (read this first)

The rest of this brief is the **plan** and is kept as written. This section records what was actually
built (by Suraj, on branch `suraj`) and where it differs from the plan. Results are in
`docs/findings.md`, and how to run everything is in the README.

| Area | Plan | As built |
|---|---|---|
| Systems | A, B, C, D, stretch B-LLM | **A, B, C built and evaluated.** D and B-LLM not built |
| NER model | bake-off (GLiNER2-PII vs OpenMed) | `urchade/gliner_multi_pii-v1` (Apache-2.0), zero-shot, CPU-only; no bake-off |
| Data | 1,500 letters, Gemini paraphrase | **2,000 letters**, 6 languages, 18 types, 35% hard cases; hand-written templates, no paraphrase; **test split built from sealed test-only templates**; hash committed |
| Evaluation | nervaluate, 1,000 bootstraps | own scorer (`evaluation/run.py`): masked, typed, strict and character recall, precision, letter leak rate; 300 bootstraps over letters; dev and test runs committed in `docs/results/` |
| Vault | Postgres, AES-256-GCM, HMAC, roles, audit | in-memory, AES-256-GCM per request, 24 h TTL; no Postgres, roles or audit |
| LLM | Gemini via `llm-proxy` service | **local first, chosen automatically**: Ollama `qwen3.5:4b`, then llama.cpp server, then stub; Gemini opt-in (free tier hit 429/503). Egress guard on every call |
| Services | Docker Compose: detector, gateway, proxy, ollama, postgres | one FastAPI process (`app/main.py`) plus the Ollama system service; Compose still has only Postgres |
| UI | React + Vite in `ui/` | single-page HTML/JS served by FastAPI (`app/static/`); the React prototype in `ui/` is unchanged |
| Hold / review layer, isolation test, round-trip utility study, robustness sets | planned | not built |

Headline (test split, 392 letters, CPU): masked recall **A 68.7% · B 87.9% · C 93.4%**; letters with a
leak 83.7% · 38.8% · 23.7%. Gates G1 to G3 still need a human to mark them in `TRACKER.md`.

---

## 0. Team playbook (applies to everything below)

The R&D team playbook is required reading. What it means for this repo:

- **Phases.** Every task in `TRACKER.md` belongs to one of the playbook's eight phases: assignment, project understanding, planning, solution design, build, test, deploy, document and handover. Don't skip a phase's checkpoints (they are tracker tasks too).
- **Before building:** the project must have been explained back to the leads with a sample input and its expected output (task P0-06), and the design agreed with the leads (P0-07). If either is still open when the human asks you to start building, remind them.
- **Core workflow first.** Get one letter going end to end (redact → LLM → restore) before polishing any single part.
- **Test and document while building**, not at the end. Every task's tests and doc updates are part of that task.
- **Compare against something simpler.** System A (rules) is our simpler baseline, and every claim compares against it.
- **No scope changes without discussion.** Adding a feature, entity, language or dataset, or dropping one, needs the leads' agreement and a decision log entry.
- **Honesty.** Report failures and uncertainty as they are. Keep measured results separate from expectations. Never present this internal POC as a client engagement. Never claim a benefit without evidence.
- **Raise blockers when they happen.** Don't wait for the end-of-day update.
- **Reproducible by someone else.** A lead must be able to clone the repo and reproduce the results. That is a handover condition.
- **Daily rhythm.** Each working day: share a start-of-day plan, attend the daily review with the leads, send an end-of-day update. `python scripts/status.py --update sod` and `--update eod` draft both from the tracker (section 3). Every other evening, show a working demo of whatever runs end to end.
- **Approvals.** Decisions go to both leads, Prajakta and Siddhant. The leads act as the DPO persona when signing off pass marks.
- **Credentials and data.** Keys live only in `.env.secrets`. Data is synthetic only.

### Submission documents

Reference material for anything we submit lives in `docs/reference/`:

| Folder | What goes there | Use it for |
|---|---|---|
| `docs/reference/org-poc-brief/` | The POC brief and dev spec sent by the org (use case 4) | The original requirements. Check scope questions against it |
| `docs/reference/brand-guidelines/` | GenAI Protos brand guidelines (fonts, colours, logos) | Every document, slide and the demo UI |
| `docs/reference/poc-approval/` | Our submitted plan (`POC_Plan_PII_Redaction.docx`). There is no org approval template | What the leads were asked to approve. Its timeline and placeholder examples are historical; this file wins where they differ |
| `docs/reference/model-benchmark/` | The model benchmark reference | The format for the model documentation and benchmark tables |

**Before writing or formatting any submission document, read the relevant reference folder first and follow its format.** If a reference file is missing, say so instead of guessing the format.

The final **project document** (`docs/project_document.md`, exported to Word with the brand applied) must use the team's mandatory structure, in this order:

1. Project name and description
2. Challenge being addressed
3. Intended users and real-world context
4. Objective, scope and success criteria
5. Our approach and why it was selected
6. Our solution and what was actually built
7. Architecture diagram (editable source: `docs/architecture/arch.svg`)
8. Related technical information, tools and dependencies
9. Test results and supporting evidence
10. Benefits or outcomes, clearly separating measured results from expectations
11. Limitations and known issues
12. Where and how the solution could be used
13. Setup instructions and recommended next steps

Because we use models (the NER model and Qwen3.5-4B), the document also needs a **model documentation** section for each one: what the model is and its exact version, relevant industry use cases, key capabilities and limitations, why it was selected, how it compares with reasonable alternatives (use "Why is this model a better fit?", never "other models can't do this"), evidence for any claimed advantage, infrastructure, deployment and cost needs, and two or three application ideas (target user and problem, how the model helps, data and integrations needed).

**Mandatory statements.** The project document (sections 10 and 11) and the findings summary must both state, in plain words:
- Reversible tokens are still personal data under GDPR. The encrypted vault is a design choice, not a compliance claim.
- Indirect identifiers (for example a rare job title plus a small town) are out of scope and listed as a limitation.
- All data is synthetic. Results are not evidence of performance on real traffic.
- New ID formats or letter types need re-testing (drift).

Final deliverables checklist: working code, completed project document, architecture diagram with editable source, test results and failure examples, setup and run instructions, demo or walkthrough, model documentation, known limitations and recommendations, and a short findings summary for content development.

---

## 1. What we are building, in one paragraph

Banks and insurers want to run frontier LLMs over customer letters and emails, but those letters contain personal data (names, phone numbers, PAN, Aadhaar, account numbers, IBANs, addresses). India's DPDP Act (core duties from 13 May 2027) and the EU's GDPR make sending that data to an outside service risky. We are building a **privacy filter that runs inside the network**. It finds personal data, swaps it for placeholders like `[NAME_1]` and `[PAN_1]`, sends only the redacted text to the external LLM, and puts the real values back into the reply. The real data never leaves the network.

**The one question the POC answers:** can a small, locally run detector catch personal data well enough to sit in front of an external LLM API, and does it beat plain rules?

**The one asset it must produce:** a recall table by identifier type and language for four systems (A, B, C, D, plus the stretch B-LLM row if built), with confidence intervals and sample counts.

```
Before:   Dear Sir, I am Rajesh Kumar, PAN AKRPK4821M, call me on +91 98450 12763.
Sent out: Dear Sir, I am [NAME_1], PAN [PAN_1], call me on [PHONE_1].
Reply:    Dear [NAME_1], we will call you on [PHONE_1] today.
Restored: Dear Rajesh Kumar, we will call you on +91 98450 12763 today.
```

**Why recall is the main metric:** a missed Aadhaar number is a leak. A wrongly masked order number only makes the LLM's answer slightly worse. So recall is primary, and precision is a floor we must not fall below. Never report one average across all entity types or languages.

---

## 2. Hard rules (never break these)

1. **No real personal data, ever.** Every letter, name and ID in this repo is synthetic and generated by our code. Never paste real customer data, a real Aadhaar or PAN, or anyone's real details into code, tests, fixtures, prompts or logs.
2. **The test split is sealed.** Never read, print, sample, score or tune on `data/splits/test.*` until gate G3. The eval CLI must refuse `--split test` unless `ALLOW_TEST_SPLIT=G3` is set *and* `TRACKER.md` shows G2 as `passed`. If a human asks you to run on test early, remind them of this rule and ask them to confirm in writing in the tracker's decision log.
3. **Tune only on dev.** Thresholds, prompts, cue lists and model choice are decided on the dev split. After G2 they are frozen.
4. **Never log real values.** Logs carry request ids, entity types, token names, counts and timings. Never the original text, never a matched value, never vault contents. Use the `safe_log` helper, never `print()` with request data.
5. **Fail closed.** If anything in detection is uncertain, times out or returns invalid output, the span stays masked. A bug must never cause a leak. A string with a distinctive ID shape is masked even when its checksum fails (section 7.1).
6. **Only the LLM proxy talks to the internet.** The detector, vault database and Ollama run on a Docker network with `internal: true`. The LLM proxy re-scans every outbound payload and blocks it if any validated ID or canary is found. *Single exception:* the labelled `baseline_unredacted` eval mode (section 4, LLM proxy), which skips the ID re-scan but still blocks canaries. It runs only with `SYNTHETIC_ONLY=true`, only for eval runs, never on canary letters, and its traffic is reported separately, never as a leak.
7. **Gemini free tier only with synthetic data.** On the unpaid tier, Google may use prompts to improve its products and humans may read them. The proxy must refuse to start unless `SYNTHETIC_ONLY=true` is set in `.env`.
8. **Restore is a privileged action.** Only callers with the `restore` role get real values back. Every restore writes an audit row.
9. **Pass marks are frozen at G2.** After that, nobody edits them. Results are reported as they come out.
10. **Don't change these rules or the shared contracts (section 6) on your own.** Propose the change to the human, and if they agree, record it in the decision log in `TRACKER.md`.

---

## 3. How to work in this repo (session routine)

This project uses `TRACKER.md` as its single source of truth for tasks, gates and decisions. The humans rely on you to keep them informed through it.

### At the start of every session
1. Run `git status` and check you are on the person's own branch (`sahana` or `suraj`), never `main`. If the tree is clean, run `git pull --rebase`. If it isn't clean, tell the human and don't pull.
2. Work out who you're working with: `git config user.name`, or ask. Map it to `Sahana` or `Suraj`.
3. Run `python scripts/status.py --me <Name>` (or `make status ME=<Name>` once the Makefile exists).
4. Show the human a short **status brief** before doing anything else:
   - today's date, current phase, next gate and days left
   - their tasks that are overdue, due today, and due next
   - anything blocked or at risk, for either person
   - decisions still waiting on the leads
5. Suggest which task to pick up next and wait for a go-ahead, unless they've already told you what to do.

### While working
- **Branches:** `main`, `sahana` and `suraj`. Each person works and commits on their own branch. Work reaches `main` only when it is finished and checked (its tracker row is `done`). Only the humans push and merge.
- Work on one tracker task at a time. Put its ID in commit messages: `P1-01: Verhoeff validator and generator`.
- Before writing code for a task, read its **Done when** column. That's the acceptance test.
- If you find a task will miss its due date, **tell the human straight away**, set the status to `at-risk` with a one-line reason, and suggest they tell their teammate.
- If something blocks you (a missing decision, a dependency not done), set the status to `blocked`, write what's needed in the Notes column, and tell the human.
- Only edit rows owned by the person you're working with. For the other person's tasks, add a note, never change their status.

### When a task is finished
1. Check its **Done when** criterion is actually met, and that `make test` and `make lint` pass.
2. Update the row: status `done`, plus a short note (a PR or commit, and the key number if there is one).
3. Add one line to the **Changelog** at the bottom of `TRACKER.md`: `YYYY-MM-DD · Name · ID · what changed`.
4. Re-run `scripts/status.py` and tell the human, in this format:

```
Done: P1-01 Indian ID library (24 Nov). 41 tests passing.
Next for you: P1-02 EU ID library, due 25 Nov.
Heads-up: G1 (dataset frozen) is in 2 days. P1-06 (Suraj) is at-risk.
```

### At the end of every session
Even if nothing finished, update the statuses of anything you touched, add a changelog line, and give the human a two-line summary of where things stand and what's next.

### Daily updates (playbook)
- **Start of day:** run `python scripts/status.py --me <Name> --update sod`, tidy the draft with the human, and they send it to the leads.
- **End of day:** first make sure today's changelog lines are in `TRACKER.md` with evidence (test counts, a metric, a commit). Then run `--update eod`. The draft covers work completed and evidence, status (on track, at risk or blocked), next steps, help or decisions needed, and scope or timeline changes. Don't invent evidence: if a line has none, leave it marked as missing for the human to fill in.

### Status values
`todo` · `doing` · `blocked` · `at-risk` · `done` · `cut` (only with a decision log entry)

---

## 4. Architecture

```
            INSIDE THE NETWORK                                        │ OUTSIDE
                                                                      │
 Letter ─► Normalise ─► Detect ─────────────► Merge ─► Tokenise ─► LLM proxy ─► Gemini
            (offset    ├ Rules + checksums      (prio,     │   (egress guard, │
             map)      ├ NER model             length)     │    only service  │
                       └ Qwen3.5-4B (D only,               │    with internet)│
                         uncertain spans)                  ▼                  │
                                                Token vault (Postgres,        │
                                                AES-256-GCM, 24h expiry)      │
                                                           ▲                  │
 Restored reply ◄──── Restore (restore role, audited) ◄────┴──── reply ◄──────┘
```

### Docker Compose services

| Service | Networks | Has internet? | What it does |
|---|---|---|---|
| `detector` | `core` | No | Normaliser, rules, NER model, escalation client, merger, tokeniser, restorer, vault access |
| `postgres` | `core` | No | Vault, restore audit, run log |
| `ollama` | `core` | No | Serves Qwen3.5-4B for system D |
| `gateway` | `core`, `edge` | Port published only | FastAPI public API on :8000. No model code. Calls `detector` and `llm-proxy` |
| `llm-proxy` | `core`, `edge` | **Yes** | The only service with LLM credentials. Re-scans outbound text with the rules and the canary list and blocks on any hit. Holds the `SYNTHETIC_ONLY` guard and the `baseline_unredacted` eval mode |

- `core` is declared with `internal: true`. `edge` is a normal bridge.
- Model weights are downloaded once by `make models`, which runs with network access, into named volumes. At runtime the detector sets `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.
- CI test `tests/isolation/test_no_egress.py`: from inside `detector`, an HTTPS request to an outside host must fail. A second test sends a payload with a planted PAN to `llm-proxy` and expects it to be blocked.

### Components

| Component | Must do |
|---|---|
| **Normaliser** | Unicode NFKC, remove zero-width characters, collapse whitespace. Keep an index map from normalised to original text. Detectors run on normalised text, and spans are mapped back to **original** offsets before merging. Also tags each sentence with script and language (`en`, `hi`, `hi-Latn` for Hinglish, `de`, `fr`, `es`). |
| **Rules detector** | A registry of `EntityRule(type, pattern, validator, context_cues)`. A validated match is masked with `validated: true`. A match whose validator fails is still masked with `validated: false` when its shape is distinctive (PAN shape always; Aadhaar or card shape with a nearby cue), otherwise it goes to the hold logic (section 7.1). Detects partial identifiers ("account ending 4521", "a/c XX4521", "card ending 1234") with cue + digit-fragment patterns. Handles IDs split by spaces, hyphens or line breaks. |
| **Model detector** | Wraps the chosen NER model (section 7). Returns spans with type, score and source `model`. CPU by default. |
| **Escalation (system D)** | Spans with `low <= score < high` go to Qwen3.5-4B via Ollama with about 200 characters of context either side, thinking turned off, and a fixed JSON schema: `{"is_pii": bool, "type": "<ENTITY>"}`. A timeout, invalid JSON or an unknown type means **keep masked**. Starting thresholds: `high=0.85`, `low=0.50`. Tune them on dev only. |
| **Merger** | Union of all spans. Validated rule hits win for structured IDs. The model wins for NAME, ADDRESS and DOB. Overlaps are resolved by priority, then length. When unsure, mask the union of the overlapping spans. |
| **Tokeniser** | Replaces spans right to left with `[LABEL_n]`, where LABEL comes from the placeholder label map (section 6.2), e.g. `PHONE_IN` → `[PHONE_1]`. A `format_preserving` config flag (off by default, stretch P2-20) swaps in realistic fake values instead of tags. Within a request, the same value always maps to the same token, using a keyed HMAC of the normalised value (IDs: strip spaces and hyphens, uppercase; names: casefold, collapse spaces). Placeholders are **request-scoped pointers**. When several letters go into one prompt (`group_id`), numbering runs across all of them so `[NAME_1]` can never mean two people. |
| **Vault** | Postgres. Each value is encrypted with AES-256-GCM (Python `cryptography`) before insert. Two keys, `VAULT_ENC_KEY` and `VAULT_HMAC_KEY`, live in `.env.secrets`, which is git-ignored and never baked into images. Rows have `expires_at = now() + 24h`, and a cleanup job runs every 15 minutes. |
| **Restorer** | Works on the placeholder labels (section 6.2). Accepts `[NAME_1]`, `NAME_1`, `[name_1]`, `[NAME 1]` and `[ NAME_1 ]`. A token not in this request's map is **invented**: flag it, never guess. A token without a number, or one that could match two values, is **ambiguous**: flag it. Returns lists of restored, unrestored, invented and ambiguous tokens. Requires the `restore` role, and writes an audit row on every call. |
| **Hold logic (review layer)** | Holds a letter for human review if it has spans in the uncertain band, if the **leftover scan** of the redacted text finds something risky (PAN-shaped strings, 12 digits that fail Verhoeff, card-shaped digits that fail Luhn, digit runs of 8 or more, email-like or UPI-like strings, a capitalised word next to a title), or if it's Hinglish or mixed script with low name confidence. Holding never changes the automatic recall numbers. |
| **LLM proxy** | OpenAI-compatible client. Gemini base URL: `https://generativelanguage.googleapis.com/v1beta/openai/`, with the model name from `GEMINI_MODEL` in `.env` (check current free-tier models at ai.google.dev). There is also a local `stub` mode that echoes placeholders back, used for tests and CI. The system prompt tells the model to keep every `[LABEL_n]` token exactly as written. **Baseline mode** `baseline_unredacted`: sends the *original* synthetic letter for the round-trip utility comparison. Allowed only when `SYNTHETIC_ONLY=true` and for eval runs; every request carries `X-Run-Mode: baseline`; skips the ID re-scan but still blocks canaries; canary letters are excluded; logged to a separate baseline log and reported separately, never counted as a leak. |
| **Gateway API** | Section 6.3. |
| **Demo UI** | React + Vite + TypeScript in `ui/`. Four panels: original with highlighted spans (confidence shown on hover), redacted prompt, LLM reply with tokens, restored reply. Plus an entity table with a confidence column, an A/B/C/D switch and a review screen for held letters. Uses GenAI Protos brand colours: primary `#1F5BF0`, charcoal `#2B2828`, navy `#0B1B29`, font Google Sans. |

---

## 5. The systems we compare

All systems share the normaliser, tokeniser, vault and restorer. Only detection changes.

| System | Detection | Config |
|---|---|---|
| **A. Rules only** | Rules registry | `configs/system_A.yaml` |
| **B. Model only** | The chosen NER model, alone | `configs/system_B.yaml` |
| **C. Hybrid** | Rules for structured IDs, model for NAME, ADDRESS, DOB, merged | `configs/system_C.yaml` |
| **D. Hybrid + escalation** | C, plus Qwen3.5-4B on the uncertain band | `configs/system_D.yaml` |
| **B-LLM. Small LLM only** (stretch, if time allows) | Qwen3.5-4B extracts all entities from the full letter, thinking off, fixed JSON schema. Timeout, invalid JSON or an unknown type fails closed (the letter is held, nothing is treated as clean) | `configs/system_BLLM.yaml` |

B-LLM is the dev spec's "small-LLM variant" arm (spec §3 item 4). It is a stretch row (P2-19): A to D come first. Optional extra row if time allows: default Microsoft Presidio, as an off-the-shelf baseline.

---

## 6. Shared contracts (frozen on day one, change only via the decision log)

### 6.1 Span

Offsets are **Python string indices (code points) into the original text**, with `end` exclusive. The UI must slice with `Array.from(text)`, not `text.slice`, so emoji or other astral characters can't shift the highlights.

```json
{"start": 18, "end": 30, "type": "NAME", "text": "Rajesh Kumar",
 "source": "rule|model|llm|gold", "score": 0.93, "lang": "en", "validated": null}
```

`validated` is `true` when a rule's validator passed, `false` when a rule masked the span on shape alone (checksum failed, section 7.1), and `null` when no validator applies (model, LLM and gold spans).

### 6.2 Entity types

| Type | Class | Notes |
|---|---|---|
| `NAME`, `ADDRESS`, `DOB` | must | context entities |
| `PAN`, `AADHAAR`, `IFSC`, `PHONE_IN`, `UPI` | must | India |
| `IBAN`, `DE_TAXID`, `FR_NIR`, `ES_DNI`, `PHONE_EU` | must | EU |
| `CARD`, `EMAIL`, `ACCOUNT_NO`, `POLICY_NO`, `CLAIM_NO` | must | both. Partial identifiers ("account ending 4521", "a/c XX4521", "A/c no. ****4521") are must-mask as `ACCOUNT_NO`; "card ending 1234" as `CARD` |
| `GSTIN`, `VOTER_ID`, `PASSPORT_IN`, `DL_IN` | nice (stretch) | India |
| `VAT_ID` | nice (stretch) | EU: DE, FR, ES formats |
| `ORG`, `LOCATION` | not masked | recorded, not scored unless part of an address |

**Placeholder labels.** Entity types stay as above everywhere internally (spans, gold labels, scoring, vault `entity_type`). Only the placeholder text uses the short label, following the org brief's style (`[ACCT_1]`):

| Entity type(s) | Placeholder label | Example |
|---|---|---|
| `NAME`, `ADDRESS`, `DOB`, `PAN`, `AADHAAR`, `IFSC`, `UPI`, `IBAN`, `CARD`, `EMAIL` | same as the type | `[NAME_1]`, `[PAN_1]` |
| `PHONE_IN`, `PHONE_EU` | `PHONE` | `[PHONE_1]` |
| `ACCOUNT_NO` | `ACCT` | `[ACCT_1]` |
| `POLICY_NO` | `POLICY` | `[POLICY_1]` |
| `CLAIM_NO` | `CLAIM` | `[CLAIM_1]` |
| `DE_TAXID` | `TAXID` | `[TAXID_1]` |
| `FR_NIR` | `NIR` | `[NIR_1]` |
| `ES_DNI` | `DNI` | `[DNI_1]` |
| stretch types (`GSTIN`, `VOTER_ID`, `PASSPORT_IN`, `DL_IN`, `VAT_ID`) | same as the type | `[GSTIN_1]` |

Numbering is per label, so a `PHONE_IN` and a `PHONE_EU` in one request become `[PHONE_1]` and `[PHONE_2]`. The vault row keeps the full entity type.

### 6.3 API (gateway)

| Endpoint | Request | Response |
|---|---|---|
| `POST /redact` | `{text, system: "A"\|"B"\|"C"\|"D", lang_hint?, group_id?}` | `{request_id, redacted_text, spans[], held: bool, hold_reasons[]}` |
| `POST /restore` | `{request_id, text}` + header `X-API-Key` with the restore role | `{restored_text, restored[], unrestored[], invented[], ambiguous[]}` |
| `POST /roundtrip` | `{text, system, task: "summarise"\|"classify_intent"\|"draft_reply"}` | every stage: spans, redacted, llm_reply, restored (restored only for the restore role) |
| `GET /health` | | status of detector, model, ollama, vault, proxy |

Errors return `{error: {code, message}}` and never echo the input text.

### 6.4 Dataset record (`data/**/*.jsonl`, one letter per line)

```json
{"doc_id": "d000123", "template_id": "t_complaint_en_07", "split": "dev",
 "lang": "hi-Latn", "doc_type": "complaint", "group_id": null,
 "hard_case_tags": ["split_id", "honorific"],
 "text": "...",
 "entities": [{"start": 0, "end": 0, "type": "PAN", "value": "...", "canonical": "..."}],
 "meta": {"seed": 42, "generator_version": "0.1.0", "paraphrase_model": "gemini-...",
          "perturbations": ["ocr_o0"], "canary": false}}
```

### 6.5 Database tables

```sql
token_map(request_id uuid, token text, entity_type text, value_ct bytea, nonce bytea,
          value_hmac bytea, created_at timestamptz, expires_at timestamptz,
          primary key (request_id, token))
restore_audit(id bigserial, request_id uuid, caller text, role text, at timestamptz,
              n_restored int, n_unrestored int, n_invented int, n_ambiguous int)
review_audit(id bigserial, request_id uuid, reviewer text, at timestamptz,
             action text, span_type text)            -- never the value
runs(run_id uuid, system text, split text, config jsonb, git_sha text,
     started_at timestamptz, metrics jsonb)
```

DB roles: `svc` can read and write `token_map` and the audit tables. `eval` is read-only on `runs`. Nobody can read plaintext values through SQL, because only ciphertext is stored.

---

## 7. Detection details

### 7.1 Structured IDs: patterns and validators

Generators and validators for each ID live **in the same module** (`idformats/<country>.py`), so making a valid ID and checking one share the same code.

| Type | Format | Validator |
|---|---|---|
| PAN | `[A-Z]{5}[0-9]{4}[A-Z]` | 4th char in `PCHFATBLJG` (holder type). For individuals, the 5th char is the surname initial. No public check character, so context cues help. **Shape rule:** any PAN-shaped string is masked as PAN even if the holder-type check fails (`validated: false`). |
| AADHAAR | 12 digits, often `4-4-4` with spaces | First digit 2 to 9. Last digit is the **Verhoeff** check digit. **Shape rule:** 12 digits that fail Verhoeff are masked as AADHAAR (`validated: false`) if an Aadhaar cue is nearby (`aadhaar`, `aadhar`, `UID`, `आधार`); otherwise the letter is held. |
| IFSC | `[A-Z]{4}0[A-Z0-9]{6}` | 5th char is `0`. Bank-code prefix list. |
| PHONE_IN | optional `+91`, `91` or `0`, then 10 digits starting 6 to 9 | Length and prefix |
| UPI | `handle@psp` | PSP handle list (`okhdfcbank`, `okicici`, `oksbi`, `okaxis`, `ybl`, `ibl`, `axl`, `paytm`, `upi`, …) |
| IBAN | country + 2 check digits + BBAN | Length table (DE 22, FR 27, ES 24, NL 18, IT 27, GB 22). Move the first 4 chars to the end, letters → numbers, then `mod 97 == 1`. Test vectors: `DE89 3704 0044 0532 0130 00`, `GB82 WEST 1234 5698 7654 32` |
| DE_TAXID | 11 digits, first not 0 | ISO 7064 MOD 11,10 check digit, plus the digit-repetition rule. Check the official spec before relying on it. |
| FR_NIR | 13 chars + 2-digit key | key = 97 − (number mod 97). Corsica: `2A` → 19, `2B` → 18 before computing. |
| ES_DNI | 8 digits + letter. NIE: `X`/`Y`/`Z` + 7 digits + letter | letter = `TRWAGMYFPDXBNJZSQVHLCKE`[n mod 23]. For NIE, replace X/Y/Z with 0/1/2 first. |
| CARD | 13 to 19 digits | **Luhn**. IIN prefixes: Visa 4, Mastercard 51–55 and 2221–2720, Amex 34/37, RuPay 60/65/81/82/508. **Shape rule:** card-shaped digits that fail Luhn are masked as CARD (`validated: false`) if a card cue is nearby (`card`, `credit`, `debit`, `Visa`, `RuPay`, `Karte`, `carte`, `tarjeta`); otherwise the letter is held. "card ending 1234" is a partial CARD. |
| EMAIL | RFC-ish | Structure |
| PHONE_EU | E.164 (`+49`, `+33`, `+34`) and local formats | Country prefix and length |
| ACCOUNT_NO, POLICY_NO, CLAIM_NO | our own invented formats, documented in `idformats/internal.py` | Prefix list plus a context cue (`a/c`, `account`, `policy`, `claim`, `khata`) |
| Partial ACCOUNT_NO / CARD | cue + digit fragment: "account ending 4521", "a/c XX4521", "A/c no. ****4521", "card ending 1234" | Cue (`ending`, `ending in`, `last 4`, masked prefix `XX`/`**`) next to 3 to 6 digits. No validator, so `validated: null`. Must-mask |
| VAT_ID (stretch) | DE `DE` + 9 digits; FR `FR` + 2 key chars + 9-digit SIREN; ES `ES` + letter/digit + 7 digits + letter/digit | Country prefix and length; FR key check where defined |

**Why shapes count without a checksum.** A real letter can contain a mistyped ID, and the brief's own example PAN `ABCDE1234F` fails the holder-type check. Leaving such strings unmasked would be a leak (hard rule 5). Validation still sets the score and the `validated` flag, and shape-only masks count in precision like any other prediction, so the cost shows up honestly in the false-masking numbers.

Required tests for each ID type:
- the brief's example `ABCDE1234F` is masked as PAN with `validated: false`
- valid test vectors pass
- property test (Hypothesis): every generated ID validates
- property test: changing any single digit makes it invalid (true for Verhoeff, Luhn and mod-97)
- detection works when the ID is split by spaces, hyphens or a line break

### 7.2 NER model: bake-off before committing

| Candidate | Strength | Gap |
|---|---|---|
| `fastino/gliner2-privacy-filter-PII-multi` (GLiNER2-PII, 205M, Apache 2.0) | Labels passed at run time. Covers EN, FR, ES, DE, IT, PT, NL. | **No Hindi.** Hinglish untested. |
| `OpenMed/privacy-filter-multilingual-v2` (Apache 2.0, MoE, about 50M active params) | 16 languages **including Hindi**, fast on CPU | Fixed label set with no Indian government IDs (the rules cover those). Romanised Hindi untested. |

- Use each model card's own loading and inference snippet. Don't assume an API, and pin the exact package versions that work.
- Bake-off: a 200-letter slice of **dev**, scoring NAME, ADDRESS and DOB recall and precision per language. Pick the higher recall per language. If they split by language, route by the normaliser's language tag. Record the decision and the numbers in the decision log.
- **Hinglish fallback:** if Hinglish NAME recall on dev is below target, fine-tune the chosen model on the Hinglish part of the **train** split. Decide by 26 Nov, run it on 27 and 28 Nov.

### 7.3 Hindi, Hinglish and mixed script

These are core languages, not extras. Structured IDs are language-independent (the rules handle them). Devanagari goes to the Hindi-capable model. Hinglish gets cue lists in the rules (`ji`, `saab`, `beta`, `Shri`, `Smt`, `Kumari`, `mera naam`, `mere pati`, `meri patni`) plus system D. **Hindi and Hinglish are always separate rows in every report.**

**DOB cues (all languages):** `janm tithi`, `janam tithi`, `जन्म तिथि`, `D.O.B`, `DOB`, `born on`, `Geburtsdatum`, `geboren am`, `date de naissance`, `né le` / `née le`, `fecha de nacimiento`.

---

## 8. Synthetic data

- **Generation:**
  1. Write templates with slots (`{NAME}`, `{PAN}` and so on).
  2. Gemini paraphrases the templates for variety, leaving the slots untouched. Verify every slot survived.
  3. Fill the slots with generated values, recording exact offsets as you fill.
  4. Apply perturbations (O↔0, l↔1, spaces or line breaks inside IDs, case, typos, spelled-out digits such as "nine eight four five…" including Hindi number words such as "nau aath chaar paanch" / "नौ आठ चार पाँच", and script mixing of Devanagari and Latin within one ID or name) and shift the offsets with them.
- **Partial identifiers:** templates include slots that produce partial account and card numbers ("account ending {ACCT_LAST4}", "a/c XX{ACCT_LAST4}", "A/c no. ****{ACCT_LAST4}", "card ending {CARD_LAST4}"), labelled as `ACCOUNT_NO` or `CARD` spans over the cue-free digit fragment plus its mask characters.
- **Size and mix:** 1,500 letters for v1. Languages: about 30% EN, 10% HI, 20% Hinglish, and 40% split across DE, FR and ES. At least 30% hard cases. 100 multi-letter prompt groups (`group_id`) to test placeholder collisions. 20 canary values.
- **Document types:** complaint, claim email, address or detail update, charge dispute, mail thread with quoted replies, short chat message, forwarded text with signature.
- **Hard cases:** names that are also common words, initials and honorifics, addresses without postcodes, split IDs, OCR noise, typos, look-alike numbers (order numbers, amounts, dates), mixed scripts, several people per letter, third parties (spouse, nominee).
- **Splits:** 60/20/20 by **template**, so no template appears in more than one split. Write `test.jsonl` once, store `test.sha256` next to it, and commit the hash.
- **Leak check on generated data:** run the rules over every letter. Any validated ID that isn't in the gold labels means the paraphrase step added personal data. Flag it for review.
- **Label review:** Sahana hand-checks 200 letters and reports the label error rate.
- **Reproducibility:** every letter records its seed, template id, generator version and paraphrase model. Gemini outputs are cached in `data/paraphrase_cache.jsonl`, keyed by template id and seed, so re-running the generator reproduces the same letters without calling Gemini again.

---

## 9. Evaluation definitions (implement exactly)

- **Strict match:** same `start`, `end` and `type`. **Lenient match:** any overlap and the same type. Report recall, precision and F1 for both.
- **Character recall (leak view):** for each gold must-mask span, the share of its characters covered by *any* predicted span, of *any* type. Masking with the wrong type still prevents a leak.
- **Document leak rate:** the share of letters with at least one must-mask gold span not fully covered.
- **False-masking rate:** predicted characters outside any gold span, divided by all non-PII characters.
- **Breakdowns:** every metric by entity type × language × system. Never a single average.
- **Uncertainty:** bootstrap 95% confidence intervals, resampling **letters** (not entities), 1,000 resamples, fixed seed. Show `n` in every cell, and flag cells with fewer than 50 entities as low-confidence.
- **Hybrid vs rules:** report the C−A and D−A recall difference on NAME and ADDRESS, with a bootstrap CI on the difference.
- **Round-trip utility (200 dev letters):** the original letter goes through the proxy's `baseline_unredacted` mode and the redacted letter through the normal path, to the same model with the same task. Canary letters are never in the baseline set. Also compare the `format_preserving` tokeniser option once on the same letters (if P2-20 is built). Metrics: intent agreement, key-fact retention in summaries, exact restoration of personal details, unrestored tokens, invented tokens, wrong-person restores on multi-letter groups (target: 0). A human scores 50 letters by rubric and an LLM judge scores the rest. Disclose which model judged.
- **Review layer (separate):** at 3 or 4 threshold settings, the share of letters held and the leak rate after review with a perfect simulated reviewer (gold labels).
- **Performance:** p50 and p95 latency per letter, throughput, peak memory and model size, CPU-only plus GPU if available, with the hardware stated.
- **Privacy run:** capture all outbound requests from a full round-trip run on the **redacted path**, scan them with the rules and the canary list, and report `canary values observed outbound: N`. Anything above 0 fails the run. Requests tagged `X-Run-Mode: baseline` are excluded from this scan and reported in their own line (request count, and canaries observed in baseline traffic, which must also be 0 because canary letters are excluded). Baseline traffic is never counted as a leak.
- **Shape-only masks:** report the count and share of predicted spans with `validated: false` per type and language. They count in precision like any other prediction.

Use `nervaluate` for strict and lenient span scoring (pin the version and check its current API), and our own code for character recall, document leak, false-masking and the bootstrap.

### Proposed pass marks (to be frozen at G2)

| Group | Recall | Precision floor |
|---|---|---|
| Checksum IDs (PAN, AADHAAR, IBAN, CARD, DE_TAXID, FR_NIR, ES_DNI) | ≥ 99% | ≥ 95% |
| Other structured (PHONE_*, EMAIL, IFSC, UPI, ACCOUNT/POLICY/CLAIM_NO) | ≥ 97% | ≥ 90% |
| DOB | ≥ 95% | ≥ 85% |
| NAME | ≥ 92% (also report against 95%) | ≥ 85% |
| ADDRESS | ≥ 88% (also report against 90%) | ≥ 80% |
| Hybrid vs rules | C or D beats A on NAME and ADDRESS, CI excludes 0 | |
| **Overall** (all must-mask types, micro-averaged) | reported, no extra mark | ≥ 85%, on top of every per-group floor |

The leads sign these off as the DPO persona (dev spec §6).

---

## 10. Gates

| Gate | Date | Condition |
|---|---|---|
| G0 | Tue 24 Nov | Plan sent and open items confirmed. Project explained back to the leads with a sample input and output. Design agreed with the leads. |
| G1 | Thu 26 Nov | Dataset v1 frozen. Test split written and its hash committed. |
| G2 | Mon 30 Nov | Pass marks and D thresholds frozen. End-to-end demo works. |
| G3 | Tue 1 Dec | One run on the test split. No tuning afterwards. |
| Hand-over | Fri 4 Dec | Project document (13 sections plus model documentation), demo, technical review with the leads, a lead reproduces the results from a fresh clone, Prajakta confirms completion. |

Gate status lives in `TRACKER.md`. Only a human can mark a gate `passed`. This table and `TRACKER.md` are the only gate definitions. The plan doc's timeline (G0 on 23 Nov) is historical.

---

## 11. Tech stack and conventions

- **Python 3.11**, managed with `uv` (lockfile committed). Formatting and lint with `ruff`. Type hints everywhere, `mypy` on `pipeline/`, `idformats/` and `vault/`.
- **Libraries:** FastAPI, Pydantic v2, `cryptography`, `psycopg` 3, Faker (`en_IN`, `hi_IN`, `de_DE`, `fr_FR`, `es_ES`), `nervaluate`, NumPy, `hypothesis`, `pytest`, `httpx`. Model libraries as each model card says.
- **Local LLM:** Ollama serving Qwen3.5-4B (2B as a CPU fallback). Check the exact tag in the Ollama library. Thinking off.
- **External LLM:** Gemini free tier through its OpenAI-compatible endpoint, synthetic data only.
- **DB:** PostgreSQL in Docker.
- **UI:** Node 20+, React, Vite, TypeScript, plain CSS modules. Build the highlighter ourselves, no annotation library.
- **Config:** `.env` for non-secrets, and `.env.secrets` for keys (git-ignored). Commit a `.env.example`.
- **Make targets** (create in P0-03): `setup`, `models`, `up`, `down`, `test`, `lint`, `data`, `eval SYSTEM= SPLIT=`, `report`, `demo`, `status ME=`.
- **Commits:** `<TaskID>: <what>`. Small PRs. Never add `Co-Authored-By: Claude` or "Generated with Claude Code" lines to commit messages or PR descriptions (Sahana, 23 Nov). `CLAUDE.md`, `CLAUDE.local.md`, `KICKOFF.md` and `.claude/` are git-ignored and stay local. No secrets and no model weights in git. **Do commit** the frozen splits in `data/splits/` and the paraphrase cache in `data/paraphrase_cache.jsonl`. Gemini paraphrasing isn't deterministic, so these files *are* the dataset. A regenerated test split would not match the committed hash.

### Repository layout

```
contracts/      shared contracts as Pydantic code (entities, span, dataset, api); docs/contracts.md is the readable copy
idformats/      generators + validators per ID type (india.py, eu.py, internal.py)
pipeline/       normalise.py rules.py model.py escalate.py merge.py tokenise.py restore.py hold.py
vault/          schema.sql, crypto.py, store.py, expiry job
proxy/          LLM proxy, stub, egress guard, SYNTHETIC_ONLY check
api/            gateway FastAPI app, auth (roles), contract tests
data/           templates/, generate.py, perturb.py, splits/ (test hash committed)
eval/           score.py bootstrap.py report.py roundtrip.py review_curve.py
configs/        system_A..D.yaml, system_BLLM.yaml (stretch), thresholds.yaml (frozen at G2)
ui/             React + Vite demo
tests/          unit/, property/, contract/, integration/, isolation/
scripts/        status.py and helpers
docs/           plan, contracts, dataset card, project document, findings summary
docs/reference/ brand guidelines, POC approval doc, model benchmark (read before writing submissions)
docs/architecture/ arch.svg (editable source of the architecture diagram)
THIRD_PARTY_LICENSES.md  licence of every model, dataset library and key dependency (P3-09)
TRACKER.md      tasks, gates, decisions, changelog
```

### Definition of done for any task
The task's code is merged with tests, `make test` and `make lint` pass, its **Done when** criterion is met, contracts and docs are updated if they changed, and `TRACKER.md` is updated with a changelog line.

---

## 12. When to stop and ask the human

- Anything that would touch the test split, change a hard rule, change a contract, or change the pass marks.
- A dependency whose licence isn't Apache 2.0, MIT or BSD.
- A model or library that doesn't behave as its card or docs say (report what you saw, don't work around it silently).
- Any sign that real personal data has entered the repo. Stop, tell the human, and don't commit.
- A task slipping by more than half a day.
