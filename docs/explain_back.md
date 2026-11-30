# Explain-back: PII redaction before LLM (P0-06)

For Prajakta and Siddhant · Sahana and Suraj · first written 23 Nov 2026 as *expected* behaviour ·
**updated 26 Nov 2026 with real output from the build** (system C, local LLM Qwen3.5-4B via Ollama).

**In one line:** a filter inside the network finds personal data in a customer letter, swaps it for
placeholders, sends only the placeholder version to the LLM, and puts the real values back into the reply.
The POC measures how much personal data it catches (recall) by ID type and language, and whether a small
local model beats plain rules.

## 1. Input: one synthetic complaint (all values made up)

```
Dear Sir,
I am Rajesh Kumar, PAN AKRPK4821M, Aadhaar 7394 2618 0533. Rs 45,000 was debited from my account ending 4521 on 3 Nov without my consent.
Mera naam Rajesh Kumar hai, please meri patni Sunita ji ko bhi +91 98450 12763 par call karein.
```

## 2. Detected spans (actual output, system C)

| Text | Type | Offsets | Found by | Score | Note |
|---|---|---|---|---|---|
| Rajesh Kumar | NAME | 15–27 | model | 1.00 | |
| AKRPK4821M | PAN | 33–43 | rules | 0.98 | pattern and holder-type check pass |
| 7394 2618 0533 | AADHAAR | 53–67 | rules | 0.80 | Verhoeff checksum **fails**; masked anyway because "Aadhaar" is right before it (`validated: false`, fail closed) |
| 4521 | ACCOUNT_NO | 114–118 | rules | 0.85 | partial ID: cue "account ending" plus digits |
| Rajesh Kumar | NAME | 158–170 | model | 1.00 | same person, so same placeholder |
| Sunita | NAME | 194–200 | model | 0.88 | Hinglish third party; "ji" left visible |
| +91 98450 12763 | PHONE_IN | 211–226 | rules | 0.90 | |

All offsets match what we predicted on 23 Nov. Rules alone (A) find the same 7 spans in this letter
because it uses phrasing they were written for. On unseen phrasing they miss far more (see
[findings.md](findings.md)).

Kept visible on purpose: **Rs 45,000** and **3 Nov**. The LLM needs them, and they don't identify anyone
on their own.

## 3. Redacted text (the only thing that goes to the LLM)

```
Dear Sir,
I am [NAME_1], PAN [PAN_1], Aadhaar [AADHAAR_1]. Rs 45,000 was debited from my account ending [ACCT_1] on 3 Nov without my consent.
Mera naam [NAME_1] hai, please meri patni [NAME_2] ji ko bhi [PHONE_1] par call karein.
```

Before sending, the egress guard re-scanned this text for PAN, Aadhaar, card, IBAN, phone and similar
shapes and found none.

## 4. LLM reply (task: draft a reply; the model only ever sees placeholders)

Actual reply from Qwen3.5-4B, running locally:

```
Dear Mr./Ms. [NAME_1],

Thank you for bringing this matter to our attention regarding the unauthorized debit of Rs 45,000 from
your account ending in [ACCT_1] on November 3rd. We sincerely apologize for any inconvenience caused and
are currently investigating the transaction with priority.

As requested, we will place a call to your wife at [PHONE_1]. ...

Sincerely,
[Bank Name] Customer Service Team
```

## 5. Restored reply

```
Dear Mr./Ms. Rajesh Kumar,

Thank you for bringing this matter to our attention regarding the unauthorized debit of Rs 45,000 from
your account ending in 4521 on November 3rd. ...

As requested, we will place a call to your wife at +91 98450 12763. ...
```

Restore report: `[NAME_1]`, `[ACCT_1]` and `[PHONE_1]` were restored, and no placeholders were invented.
`[Bank Name]` is the LLM's own filler, not one of our placeholders, so it is left as is. A placeholder the
LLM made up, such as `[NAME_3]`, is flagged and never guessed. The real values sit in an encrypted
in-memory vault for 24 hours.

## 6. The systems

- **A. Rules** (built): patterns, checksums and cue words.
- **B. Model** (built): GLiNER multi-PII, a small multilingual NER model, alone.
- **C. Hybrid** (built): rules for IDs, the model for names, addresses and DOB, merged (the table above).
- **D. Hybrid + escalation** (not built): C plus a local Qwen3.5-4B second opinion on uncertain spans such
  as "Sunita ji". Qwen3.5-4B is already running locally as the round-trip LLM.

## Still to confirm with the leads

1. Pass marks per identifier type (project brief §9), now that real numbers exist.
2. Whether a human review hold for uncertain letters should be built next. Recommended: test-split leak
   rate is 23.7% of letters for C.
3. Placeholder style `[ACCT_1]`, `[PHONE_1]`, and partial IDs such as "account ending 4521" counted as
   must-mask. Both are implemented this way.
