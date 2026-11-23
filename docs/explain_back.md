# Explain-back: PII redaction before LLM (P0-06)

For Prajakta and Siddhant · Sahana and Suraj · 23 Nov 2026 · **Nothing here is built or measured yet. This is the expected behaviour we are asking you to confirm.**

**In one line:** a filter inside the network finds personal data in a customer letter, swaps it for placeholders, sends only the placeholder version to the external LLM, and puts the real values back into the reply for an authorised user. The POC measures how much personal data it catches (recall), by ID type and language, and whether a small local model beats plain rules.

## 1. Input: one synthetic complaint (all values made up; the Aadhaar has a valid checksum only)

```
Dear Sir,
I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 7394 2618 0533. Rs 45,000 was debited from my account ending 4521 on 3 Nov without my consent.
Mera naam Rajesh Kumar hai, please meri patni Sunita ji ko bhi +91 98450 12763 par call karein.
```

## 2. Detected spans (expected, system C)

| Text | Type | Offsets | Found by | Note |
|---|---|---|---|---|
| Rajesh Kumar | NAME | 15–27 | model | |
| AKRPK4821M | PAN | 33–43 | rules | pattern + holder-type check passes |
| 7394 2618 0533 | AADHAAR | 53–67 | rules | Verhoeff checksum passes |
| 4521 | ACCOUNT_NO | 114–118 | rules | partial ID: cue "account ending" + digits |
| Rajesh Kumar | NAME | 158–170 | model + "mera naam" cue | same person → same placeholder |
| Sunita | NAME | 194–200 | model | Hinglish third party; likely an uncertain span (system D asks the local LLM) |
| +91 98450 12763 | PHONE_IN | 211–226 | rules | |

Kept visible on purpose: **Rs 45,000** and **3 Nov**. The LLM needs them, and they don't identify anyone on their own.

## 3. Redacted text (the only thing that leaves the network)

```
Dear Sir,
I am [NAME_1], PAN [PAN_1], Aadhaar [AADHAAR_1]. Rs 45,000 was debited from my account ending [ACCT_1] on 3 Nov without my consent.
Mera naam [NAME_1] hai, please meri patni [NAME_2] ji ko bhi [PHONE_1] par call karein.
```

## 4. LLM reply (task: draft a reply; the model only ever sees placeholders)

```
Dear [NAME_1], we have raised a dispute for the Rs 45,000 debit on your account ending [ACCT_1]. We will call you and [NAME_2] ji on [PHONE_1] within two working days.
```

## 5. Restored reply (only for callers with the restore role; every restore is audited)

```
Dear Rajesh Kumar, we have raised a dispute for the Rs 45,000 debit on your account ending 4521. We will call you and Sunita ji on +91 98450 12763 within two working days.
```

Callers without the role get the step 4 version. A placeholder the LLM made up (e.g. `[NAME_3]`) is flagged, never guessed. The real values sit in an encrypted local vault for 24 hours.

## 6. The four systems we compare (same pipeline, only detection changes)

- **A. Rules:** patterns + checksums. Expected to catch PAN, Aadhaar, phone and the partial account number here, and to miss most names (it may catch the one after "mera naam"). **B. Model:** a small local NER model alone.
- **C. Hybrid:** rules for IDs, model for names, addresses and DOB, merged (the table above).
- **D. Hybrid + escalation:** C, plus a local Qwen3.5-4B second opinion on uncertain spans such as "Sunita ji". If it fails or is unsure, the span stays masked.

## Please confirm

1. Is this the right understanding of the POC: recall by ID type and language, A to D, synthetic letters, real data never leaves?
2. Placeholder style `[ACCT_1]`, `[PHONE_1]` (following the brief), and partial IDs such as "account ending 4521" counted as must-mask?
3. Amounts and ordinary dates stay visible; only dates of birth are masked?
