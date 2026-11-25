# Design review: PII redaction before LLM

For Prajakta and Siddhant · Sahana and Suraj · 25 Nov 2026

This page is for the design review. It shows how the filter is put together, what we chose and what we rejected, and the decisions we need from you. The explain-back page (`docs/explain_back.md`) walks one sample letter through every step. The full diagram is `docs/architecture/arch.svg`.

**Status in one line:** the design is set. The shared data formats, the gateway (on a stub pipeline), the scorer and a demo screen are built and tested. Detection, the dataset, the vault and the LLM proxy are not built yet. No results exist yet.

## 1. What we ask you to agree today

1. The design below (components, data flow, the four systems A to D).
2. The scope additions since the plan (section 6). Each one comes from the brief or the dev spec.
3. The open decisions D1 to D9 in `TRACKER.md`. Our proposals stand unless you change them. D10 and D11 are questions about the brief and don't block anything.

## 2. The design in one picture

```
            INSIDE THE NETWORK                                        │ OUTSIDE
 Letter ─► Normalise ─► Detect ─────────► Merge ─► Tokenise ─► LLM proxy ─► Gemini
                        ├ Rules + checksums              │     (only service with
                        ├ NER model                      │      internet; re-scans
                        └ Qwen3.5-4B (system D only)     ▼      everything going out)
                                                Encrypted vault (24h)
 Restored reply ◄── Restore (restore role only, audited) ◄──── reply ◄──┘
```

| Step | What it does | Fails closed how |
|---|---|---|
| Normalise | Cleans Unicode, keeps a map back to the original offsets, tags each sentence's language | Offsets always refer to the original letter |
| Detect | Rules with checksums for IDs; a local NER model for names, addresses and dates of birth; in system D a local LLM gives a second opinion on unsure spans | An ID shape with a failed checksum is still masked. A local LLM timeout or bad answer keeps the span masked |
| Merge | Combines all spans. Rules win for IDs, the model wins for names and addresses | When unsure, masks the union |
| Tokenise | Replaces each value with `[NAME_1]`, `[PAN_1]` and so on. The same value always gets the same placeholder within a request or a group of letters | |
| Vault | Postgres. Each value encrypted (AES-256-GCM), deleted after 24 hours | Only ciphertext is stored |
| LLM proxy | The only service with internet access. Sends the redacted text to Gemini (free tier, synthetic data only) | Re-scans every outgoing payload and blocks it on any ID or canary value. Refuses to start unless `SYNTHETIC_ONLY=true` |
| Restore | Puts real values back into the reply | Only for the restore role. Every call is audited. A placeholder the LLM made up is flagged, never guessed |
| Hold for review | Holds a letter for a person when anything looks risky | Never changes the automatic recall numbers |

Detection, the vault and the local LLM run on a Docker network with no internet route. A CI test proves the detector cannot reach the outside.

## 3. The four systems we compare

All four share every step except detection, so any difference comes from detection alone.

| System | Detection | Why it's in the comparison |
|---|---|---|
| A. Rules | Patterns, checksums, cue words | The simpler baseline every claim is measured against |
| B. Model | Local NER model only | Shows what the model adds on its own |
| C. Hybrid | Rules for IDs, model for names, addresses, DOB | Our main candidate |
| D. Hybrid + check | C plus Qwen3.5-4B on unsure spans only | Tests whether a second opinion lifts recall on hard names |
| B-LLM (stretch) | Qwen3.5-4B reads the whole letter | The dev spec's "small LLM" arm, only if time allows |

## 4. Choices we made, and what we rejected

| Choice | Alternatives we looked at | Why we chose it |
|---|---|---|
| Detect inside the network | A cloud PII service (for example a cloud DLP API) | A cloud service would mean sending the personal data out to find it, which defeats the purpose |
| Hybrid of rules and model | Rules only; model only | Rules are near-perfect on checksum IDs but weak on names. Models are the reverse. We measure all three rather than assume |
| NER model chosen by a bake-off on 200 dev letters | GLiNER2-PII (no Hindi) vs OpenMed multilingual (has Hindi, fixed labels) | Neither covers everything. We pick by measured recall per language and can route by language |
| Local LLM only on the unsure band | LLM on every span or every letter | Keeps latency and CPU cost down. The stretch B-LLM row measures the "whole letter" option |
| Placeholders like `[NAME_1]` | Fake but realistic values | Placeholders are easy to restore and audit. Realistic fakes are a stretch option compared once |
| Encrypted vault with 24h expiry | No mapping kept; in-memory map | We need the mapping to restore the reply, and an audit trail of who restored what |
| Fail closed everywhere | Fail open for better precision | A missed Aadhaar is a leak. A wrongly masked order number only makes the answer slightly worse |
| Synthetic letters, paraphrased by Gemini | Real or anonymised letters | Real data isn't allowed. Paraphrasing adds variety, and every slot is checked to survive it |
| Split by template, test split sealed until one final run | Random split by letter | The same template in train and test would inflate results |
| Optional Presidio row | | An off-the-shelf comparison if time allows |

## 5. How we measure (proposed pass marks, frozen at G2 on 30 Nov)

Recall is the main measure. Precision is a floor. Everything is reported by ID type and language, with Hindi and Hinglish always separate. Every number has a 95% confidence interval and its sample size. Cells under 50 entities are flagged.

| Group | Recall | Precision floor |
|---|---|---|
| Checksum IDs (PAN, Aadhaar, IBAN, card, DE tax ID, FR NIR, ES DNI) | 99% or more | 95% |
| Other structured (phones, email, IFSC, UPI, account, policy, claim numbers) | 97% or more | 90% |
| Date of birth | 95% or more | 85% |
| Name | 92% or more (also shown against 95%) | 85% |
| Address | 88% or more (also shown against 90%) | 80% |
| Hybrid vs rules | C or D beats A on names and addresses, interval excludes zero | |
| Overall | reported | 85%, on top of every group floor |

Also measured: document leak rate, false-masking rate, round-trip answer quality with and without redaction (200 dev letters), latency and memory, and a privacy run that counts canary values seen outbound (must be 0). You sign off the pass marks as the DPO persona.

## 6. Scope additions since the plan, for your agreement

Each one fills a gap we found when we checked the plan against the brief and the dev spec on 23 Nov.

| Addition | Why |
|---|---|
| Partial account and card numbers ("account ending 4521") are masked | The brief's own example masks "account ending 4521" as `[ACCT_1]` |
| An ID-shaped string is masked even if its checksum fails (marked as unvalidated) | The brief's example PAN `ABCDE1234F` fails the PAN check. Leaving it unmasked would be a leak |
| Short placeholder labels (`[PHONE_1]`, `[ACCT_1]`) | Matches the brief's style |
| A labelled "baseline" mode that sends the original synthetic letter to the LLM, for the answer-quality comparison only | The dev spec compares original vs redacted through the same LLM. Never used on canary letters, reported separately, never counted as a leak |
| Overall precision floor of 85% | Stops a system passing by masking everything |
| Stretch only: B-LLM row, realistic fake values, EU VAT IDs | Dev spec asks for them if time allows. Built only after A to D work |
| Each detected item in the API reply also carries its placeholder (proposed 25 Nov) | Lets the demo screen link a highlight to its placeholder without guessing. Internal API only, pending Suraj's agreement |

## 7. What's built so far (measured facts only)

| Part | State | Evidence |
|---|---|---|
| Shared data formats as code | Built, waiting for Suraj's review | 73 automated checks pass |
| Gateway API (redact, restore, round trip, health) | Built on a stub pipeline. The stub only knows three patterns and is labelled as a stub everywhere | 35 automated checks pass, including "restore without the role is refused", "errors never echo the letter" and "logs never contain values" |
| Scorer (strict and lenient recall, character recall, document leak, false masking) | Built. The sealed test split is refused in code | 32 automated checks pass. No real numbers until the dataset exists |
| Demo screen | Preview of the sample letter, plus a live mode through the gateway stub | 13 automated checks pass |
| Detection, dataset, vault, LLM proxy | Not started | |

## 8. Risks and what we need from you

| Risk | Effect | What would help |
|---|---|---|
| Decisions D1 to D9 still open | We are building on our proposals | Your answers, or a "go with your proposals" |
| Project setup, ID checks and hardware check (Suraj) are a day behind | The dataset freeze on 26 Nov is at risk | Agreement to move the dataset freeze by up to a day if needed |
| Gemini free tier may change or rate-limit | Paraphrasing and the round trip need it | A paid key, or agreement to use the local stub for the round trip if blocked |
| Hinglish names may be hard for both NER models | Name recall in Hinglish may miss the mark | Already planned: fine-tune decision on 26 Nov, run 27 to 28 Nov |
