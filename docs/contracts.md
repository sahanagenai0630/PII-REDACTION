# Shared contracts

The data shapes every part of the system agrees on. Code: `privacy_gateway/contracts/` (Pydantic v2). Tests: `tests/contract/`.
Changing any of this needs both owners to agree and an entry in the decision log in `TRACKER.md`.

## 1. Span

One piece of detected (or gold) personal data.

```json
{"start": 15, "end": 27, "type": "NAME", "text": "Rajesh Kumar",
 "source": "model", "score": 0.93, "lang": "en", "validated": null}
```

| Field | Meaning |
|---|---|
| `start`, `end` | Python string indices (code points) into the **original** text, `end` exclusive. The UI slices with `Array.from(text)`, never `text.slice`, so emoji can't shift highlights. |
| `type` | An entity type (section 2). |
| `text` | The exact original characters. Hidden from `repr()` and `str()` so it can't reach a log by accident. |
| `source` | `rule`, `model`, `llm` or `gold`. |
| `score` | 0 to 1. Required for predictions, absent (`null`) for gold. |
| `lang` | `en`, `hi`, `hi-Latn` (Hinglish), `de`, `fr`, `es`. |
| `validated` | `true`: a rule's validator passed. `false`: a rule masked it on shape alone because the checksum failed (e.g. the brief's `ABCDE1234F`). `null`: no validator applies (model, llm, gold). Only rule spans may set it. |

Rejected: empty or reversed offsets, `text` length not matching the offsets, unknown types or languages, extra fields.

## 2. Entity types and placeholder labels

| Class | Types |
|---|---|
| Must mask (a miss is a leak) | `NAME`, `ADDRESS`, `DOB`, `PAN`, `AADHAAR`, `IFSC`, `PHONE_IN`, `UPI`, `IBAN`, `DE_TAXID`, `FR_NIR`, `ES_DNI`, `PHONE_EU`, `CARD`, `EMAIL`, `ACCOUNT_NO`, `POLICY_NO`, `CLAIM_NO` |
| Nice to mask (stretch) | `GSTIN`, `VOTER_ID`, `PASSPORT_IN`, `DL_IN`, `VAT_ID` |
| Recorded, not masked | `ORG`, `LOCATION` |

Partial numbers ("account ending 4521", "a/c XX4521", "card ending 1234") are must-mask as `ACCOUNT_NO` or `CARD`.

Placeholders use a short label, in the brief's style. Entity types stay unchanged everywhere else.

| Entity type | Label | Example |
|---|---|---|
| `PHONE_IN`, `PHONE_EU` | `PHONE` | `[PHONE_1]` |
| `ACCOUNT_NO` | `ACCT` | `[ACCT_1]` |
| `POLICY_NO` / `CLAIM_NO` | `POLICY` / `CLAIM` | `[POLICY_1]` |
| `DE_TAXID` / `FR_NIR` / `ES_DNI` | `TAXID` / `NIR` / `DNI` | `[NIR_1]` |
| every other masked type | the type itself | `[NAME_1]`, `[PAN_1]`, `[VAT_ID_1]` |

Numbering is per label within a request (or across a `group_id`). `placeholder(type, n)` builds the canonical form and `parse_placeholder()` reads it back strictly. Tolerant matching (`NAME_1`, `[name 1]`) is the restorer's job.

## 3. Dataset record (`data/**/*.jsonl`, one letter per line)

| Field | Rule |
|---|---|
| `doc_id` | `d` + 6 digits |
| `template_id`, `split` | split is `train`, `dev` or `test`, decided by template |
| `lang` | as in the Span |
| `doc_type` | `complaint`, `claim_email`, `detail_update`, `charge_dispute`, `mail_thread`, `chat_message`, `forwarded_signature` |
| `group_id` | set for multi-letter prompt groups, else `null` |
| `hard_case_tags` | free tags such as `split_id`, `honorific`, `third_party` |
| `text` | the letter (hidden from `repr`) |
| `entities` | `{start, end, type, value, canonical}`. Validation checks `text[start:end] == value` for every entity, and the error never echoes the value |
| `meta` | `seed`, `generator_version`, `paraphrase_model`, `perturbations`, `canary` |

`record.gold_spans()` turns the entities into gold Spans for the scorer.

## 4. Gateway API

### 4.1 As built (26 Nov 2026, `app/main.py`)

The sections above (span, entity types, placeholder labels, dataset record) are implemented exactly. Detection
returns contract `Span` objects, and the dataset files validate as `DatasetRecord`. The gateway was built
smaller than the planned contract in 4.2: one process, no roles, no hold logic.

| Endpoint | Request | Response |
|---|---|---|
| `POST /api/redact` | `text`, `system` (`A`, `B`, `C`), `lang?` | `request_id`, `system`, `lang`, `latency_ms`, `redacted_text`, `spans` (each: `start`, `end`, `type`, `text`, `source`, `score`, `validated`, `placeholder`) |
| `POST /api/restore` | `request_id`, `text` | `restored_text`, `restored`, `unrestored`, `invented` (lists of placeholders) |
| `POST /api/roundtrip` | `text`, `system`, `task` (`draft_reply`, `summarise`, `classify_intent`), `lang?`, `provider?` (`auto`, `ollama`, `llamacpp`, `stub`, `gemini`; normally omitted, default `auto`) | the redact fields, plus `blocked`, `provider`, `llm_reply`, `restored_text`, `restore`; on a guard hit `blocked: true` and `blocked_types`; on an LLM failure `llm_error` |
| `GET /api/health` | | `status`, `model`, `model_loaded`, `llm` (the LLM in use), `vault_entries` |
| `GET /api/samples`, `GET /api/results` | | demo letters; evaluation results |

Differences from 4.2:
- Paths are under `/api/`.
- `lang` replaces `lang_hint`.
- No `group_id`, no `held` or `hold_reasons`, no restore role or `X-API-Key`, and no `ambiguous` list.
- Span `text` is returned to the in-network UI so it can show the entity table. It is never sent to the LLM.
- The 50,000-character limit and the error shape `{"error": {"code", "message"}}`, which never echoes the
  input, are kept.

### 4.2 Planned contract (not yet built)


| Endpoint | Request | Response |
|---|---|---|
| `POST /redact` | `text`, `system` (`A`, `B`, `C`, `D`, or stretch `BLLM`), `lang_hint?`, `group_id?` | `request_id`, `redacted_text`, `spans`, `held`, `hold_reasons` |
| `POST /restore` | `request_id`, `text`, header `X-API-Key` with the restore role | `restored_text`, `restored`, `unrestored`, `invented`, `ambiguous` (lists of placeholders, never values) |
| `POST /roundtrip` | `text`, `system`, `task` (`summarise`, `classify_intent`, `draft_reply`), `lang_hint?` | `request_id`, `spans`, `redacted_text`, `held`, `hold_reasons`, `llm_reply`, and for the restore role only `restored_text` and `restore` |
| `GET /health` | | `status` plus `detector`, `model`, `ollama`, `vault`, `proxy`, each `ok`, `degraded` or `down` |

Hold reasons: `uncertain_band`, `leftover_scan`, `hinglish_low_confidence`, `unvalidated_shape_no_cue`.

**Spans in API responses (proposed 25 Nov, pending Suraj's agreement).** `/redact` and `/roundtrip` return `RedactedSpan`: a Span plus `placeholder`, the exact placeholder that replaced it in `redacted_text` (for example `[PHONE_1]` for a `PHONE_IN` span). It is required for masked types, its label must match the span's type, and it is `null` only for types that are never masked (`ORG`, `LOCATION`). The demo UI uses it to link each highlight to its placeholder without guessing. Span itself is unchanged.

**Roles.** No `X-API-Key`: anonymous, may redact and run the round trip. `redact` role: the same, named in logs. `restore` role: may also call `/restore`, and gets `restored_text` from `/roundtrip`. An unknown key returns 401, `/restore` without the restore role returns 403. Keys live in `GATEWAY_API_KEYS` in `.env.secrets` as `key:caller:role` entries.

**Held letters.** `/roundtrip` on a letter the hold logic holds returns 409 `held_for_review` and does not call the LLM (fail closed). Proposed 25 Nov with the gateway skeleton.

Texts are limited to 50,000 characters. Errors are always `{"error": {"code", "message"}}` and never echo the input text.
