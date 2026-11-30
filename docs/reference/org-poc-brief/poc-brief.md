# POC brief: Redacting personal data before prompts leave your network

Source: assignment message from Prajakta to Sahana G and Suraj Surve. Copied as received.

- **Description:** Teams want frontier models but cannot send personal data to them. The POC tests whether a small in-boundary model detects and masks personal data with high enough recall to sit in front of external APIs.
- **Focus technology:** Small NER/LLM model, rules baseline (regex + dictionaries), reversible tokenisation, local inference.
- **Industry and use case:** Banking and insurance customer correspondence; India and EU.
- **ICP:** Firm adopting cloud LLMs under privacy law; DPO and CISO buy; platform team operates.
- **Geography:** India (DPDP core obligations May 2027) and EU [S30].
- **Why recommended now:** Observed: DPDP core obligations apply from May 2027 [S30]. Inference: a measurable redaction layer is a common prerequisite for cloud LLM use.
- **Proof and feasibility:** Pass if recall exceeds a target on Indian and EU identifier formats. Metric: entity recall/precision vs rules baseline. Data: synthetic multilingual records. ~2–3 weeks. Cross-tag: EDGE.
- **Discovery angle:** "PII redaction before LLM"; How do we use ChatGPT-class models without sending personal data? Asset: recall table by identifier type.
- **Priority / evidence confidence:** High / Medium.

## Problem statement (as explained with the assignment)

Banks and insurers want to use powerful AI models like ChatGPT or Claude on customer emails and letters. Those letters are full of personal data: names, phone numbers, PAN and Aadhaar numbers, bank accounts, IBANs. Privacy laws make it risky to send that data to an outside AI service. That's India's DPDP Act (main duties start May 2027) and the EU's GDPR.

The idea is to put a small "privacy filter" model inside the company's own network. Before a prompt goes out, the filter finds the personal data and swaps it for placeholders:

- Before: "Dear Rajesh Kumar, your PAN ABCDE1234F and account ending 4521…"
- Sent out: "Dear [NAME_1], your PAN [PAN_1] and account ending [ACCT_1]…"

The outside AI writes its answer using the placeholders. When the answer comes back, the filter puts the real values back in. The real data never leaves the building.

What the POC would test: does the small model catch enough of the personal data? Missing even one Aadhaar number is a leak, so the key measure is recall: how much of the personal data it finds. The test would:

- Compare the small model against a simple rules-based approach (pattern matching plus word lists).
- Use made-up but realistic letters in several languages, covering Indian and EU ID formats.
- Produce a table showing how well each type of ID was caught.

## Notes from the assignment

- The tech stack in the dev spec is a suggestion, not a requirement. The team is free to choose the best approach and stack.
- Team: Sahana and Suraj. Leads: Prajakta and Siddhant.
- Timeline agreed with the team: working POC by 30 Nov, with 4 to 5 extra days for testing and write-up.
