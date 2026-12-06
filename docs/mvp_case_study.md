# Privacy Gateway: Using Any AI Without Giving Away Personal Details

December 2026

Internal R&D project · Data privacy for generative AI · Synthetic data only

**Contents**

- 00 Executive Summary
- 01 Problem Statement
- 02 Our Approach
- 03 Outcome
- 04 Screenshots
- 05 Tech Stack & Ecosystem
- 06 Limitations
- 07 FAQs

## 00 Executive Summary

GenAI Protos built **Privacy Gateway**, a privacy filter that sits inside a company's own network, between its
people and any outside AI. It finds the personal details in a letter, review, email, chat, PDF, Word file or
spreadsheet, swaps each one for a placeholder such as `[NAME_1]`, sends only the placeholders to the AI, and
puts the real details back into the answer for staff who are allowed to see them.

It started as a proof of concept on customer letters. On 392 sealed letters in six languages, in wording it
had never seen, it hid **93.1%** of personal details against **68.7%** for simple rules, and cut the
personal values that would reach the AI from **413 to 51 (88% fewer)**. It then grew into a product: any
content, any file, follow-up questions, the company's own words, and a browser extension that protects
ChatGPT, Gemini, Copilot, Claude and any other chat site the moment someone presses Send. On 300 mixed
reviews and complaints in US and UK formats, the product hides **96.0%** of personal details, against
**27.9%** for rules alone.

## 01 Problem Statement

Banks, insurers and retailers want to use frontier AI on customer messages, but those messages are full of
names, phone numbers, card numbers, account numbers and addresses. Privacy laws such as India's DPDP Act
and Europe's GDPR make sending that data to an outside service risky, and cloud redaction tools have to
receive the data in order to hide it.

What a company needs:

- A filter that runs inside its own network, so real details never leave
- Protection for any content its people paste or upload, not only one kind of letter
- Its own words (product names, project names, staff codes) kept private, without code changes
- Protection inside the AI chat sites people already use, without changing how they work
- Proof it can trust: what was found, how sure the check was, and what was actually sent
- A fair comparison with the simpler option, plain rules

## 02 Our Approach

We built the product around one rule: **the AI only ever receives placeholders**, and if any check is unsure
or fails, nothing is sent.

- **A hybrid detector.** Rules check ID numbers digit by digit with their check digits (India, EU, US and UK
  formats, plus partial numbers such as "card ending 4521"). A compact name-and-address model (GLiNER, on
  CPU) finds names and addresses. The company's own word list is matched exactly, and similar words are
  found by the model without retraining.
- **Placeholders with one numbering.** The same person keeps the same placeholder across a whole document, a
  follow-up conversation, or every message in an extension chat, so the answer always goes back to the
  right person.
- **Layers of safety.** Unsure items wait for a person; the exact outgoing text is scanned again and blocked
  on any ID number; the AI's answer is checked for invented placeholders and made-up numbers; every mood
  judgement must quote the text.
- **A trust report on every request.** A plain-language checklist of what was scanned, what found it, how
  sure it was, what was sent, and who saw the real details.
- **A consumer-grade experience.** Details light up the moment text is pasted; one tap asks the AI; the
  answer comes first and the proof is one tap away.
- **Measured against rules every time.** Each evaluation reports the rules-only result next to ours.

### From proof of concept to product

| | Proof of concept | Product today |
|---|---|---|
| Content | Customer letters | Any text, PDF, Word, Excel, CSV, spreadsheets of reviews |
| Where | One web app | Web app, and a browser extension on any AI chat site |
| What the AI does | Summarise, classify, draft a reply | Plus mood with quotes, questions, and follow-up questions like a chat |
| Company words | None | Type a word or upload a spreadsheet |
| Formats | India and EU | Plus US and UK |
| Proof | Results page | A trust report behind every answer |

### System Architecture & Flow

Every request follows the same path inside the company: input check, full scan of every character, mask,
hold if unsure, final check, then the AI. The answer is checked and the real details are put back only for
permitted staff.

![Figure 1 · Privacy Gateway: what stays inside the company, and the only line placeholders cross](architecture/mvp_arch.png)

## 03 Outcome

- **93.1% of personal details hidden in unseen letters** (proof of concept, 392 sealed letters in six
  languages), against 68.7% for rules, at 96% precision.
- **88% fewer personal values would reach the AI** than with rules: 51 against 413.
- **96.0% of personal details hidden in mixed reviews and complaints** (300 texts, 705 details, US and UK
  formats), against 27.9% for rules alone and 83.6% for the proof-of-concept detector.
- **Every new format at 100%:** US Social Security, routing numbers, UK National Insurance, sort codes and
  the company's own words.
- **10 of 10 planted values blocked** by the final check, as if detection had missed them.
- **60-page documents fully masked:** 106 of 106 planted details, about 1.4 seconds a page on a laptop CPU.
- **Mood right in 90.0% of masked texts** with the local AI, against 65.0% for a keyword method, and the same
  mood with and without masking in 92.5% of texts.
- **One numbering per chat in the extension:** across three messages the same two people kept the same
  placeholders, and one answer came back with all four real details.

### Hiding personal details, by method (300 texts, 705 details)

| Kind of detail | n | Rules only | POC detector | **Product** |
|---|---:|---:|---:|---:|
| Names | 315 | 9.5% | 91.1% | **91.1%** |
| Phones (US, UK) | 90 | 2.2% | 100% | **100%** |
| Emails | 75 | 100% | 100% | **100%** |
| Addresses (US, UK) | 45 | 33.3% | 100% | **100%** |
| Company words | 30 | 0% | 6.7% | **100%** |
| US Social Security numbers | 30 | 0% | 0% | **100%** |
| **All kinds** (95% CI) | 705 | 27.9% (24.9–31.1) | 83.6% (81.2–86.0) | **96.0% (94.6–97.4)** |
| Texts with any detail left visible | 300 | 89.3% | 34.3% | **9.3%** |

Synthetic texts only. Confidence intervals: bootstrap over texts, 1,000 resamples.

## 04 Screenshots

The product as a person uses it, on synthetic examples.

![Screenshot 1 · Protect starts empty: paste or drop anything, or pick an example](mvp/screens/01_start_empty.png)

![Screenshot 2 · Details light up on paste, with no button to press](mvp/screens/02_details_hidden_on_paste.png)

![Screenshot 3 · One tap: a three-stop tracker follows the work](mvp/screens/03_tracker.png)

![Screenshot 4 · The answer comes back with the real details in place](mvp/screens/04_answer_real_details.png)

![Screenshot 5 · Follow-up questions, with the same placeholders](mvp/screens/05_follow_up.png)

![Screenshot 6 · How it was protected: the text stays here, the AI saw placeholders only](mvp/screens/06_what_the_ai_saw.png)

![Screenshot 7 · A spreadsheet of 40 reviews, read row by row](mvp/screens/08_spreadsheet_rows.png)

![Screenshot 8 · A bank statement summarised without its details leaving](mvp/screens/09_bank_statement_summary.png)

![Screenshot 9 · To check: anything unsure waits for a quick look](mvp/screens/11_to_check.png)

![Screenshot 10 · Your company's words, hidden like any personal detail](mvp/screens/12_your_words.png)

![Screenshot 11 · Results, always compared with simple rules](mvp/screens/13_results.png)

![Screenshot 12 · The extension: Protect this site, one tap](mvp/screens/17_ext_popup_protect_site.png "8")

![Screenshot 13 · A chat site receives placeholders only, one numbering across messages](mvp/screens/19_ext_chat_placeholders_only.png)

![Screenshot 14 · Put back: the real details return to the answer](mvp/screens/20_ext_put_back.png "8")

## 05 Tech Stack & Ecosystem

Everything runs on one ordinary machine inside the company; only the AI call leaves, with placeholders.

| Layer | What we used |
|---|---|
| Gateway and API | Python 3.11, FastAPI, Pydantic v2 |
| Detection | Rules with check digits (Verhoeff, Luhn, mod 97, ABA and more); GLiNER name-and-address model on CPU |
| Local AI | Qwen3.5 through Ollama, thinking off, fixed answer format |
| Outside AI | Gemini through its OpenAI-compatible endpoint, synthetic data only |
| Vault | AES-256-GCM encrypted placeholder map, 24-hour expiry |
| Files | pypdf, python-docx, openpyxl |
| Web app | React, Vite, TypeScript, plain CSS modules, GenAI Protos brand |
| Browser extension | Chrome and Edge, Manifest V3; talks only to the company's gateway |
| Deployment | Docker Compose; the detector needs no internet at run time |
| Evaluation | Our own scorer with bootstrap intervals, and the rules-only baseline every time |

## 06 Limitations

- **Synthetic data only.** All letters, reviews and files were generated by our code; the same team wrote
  the texts and the rules, so the numbers are an upper bound. They are not evidence of performance on real
  customer traffic.
- **Placeholders are still personal data under the GDPR**, because they can be reversed. The encrypted vault
  is a design choice, not a compliance claim.
- **Indirect identifiers are out of scope:** a rare job title plus a small town can still identify someone.
- **New ID formats or content types need re-testing** before relying on these numbers.
- **Names are where the next gains are** (91.1% on mixed reviews); Hindi in Devanagari script is the largest
  language opportunity, with a Hindi-capable model as the planned step.

**Use AI on customer data, safely.** The same gateway can sit in front of any AI your teams use, on your
hardware. Let's explore your idea at genaiprotos.com.

## 07 FAQs

**What is Privacy Gateway?**
A filter inside your network that hides personal details before any outside AI sees them, and puts them
back into the answer for staff who are allowed to see them.

**Does the AI ever see real data?**
The design sends only placeholders, and a final check blocks any recognisable ID number before a message
leaves. Anything unsure waits for a person.

**Why not just use rules?**
Rules are excellent with neatly typed ID numbers but cannot recognise names. On mixed reviews they hid 27.9%
of details; the product hid 96.0%.

**Do people have to change how they use AI?**
No. With the extension they type as usual and press Send in the AI tool they already use.

**Can it keep our own product and project names private?**
Yes. Type a word or upload a spreadsheet; no code changes are needed.

**Can GenAI Protos set this up on our systems?**
Yes. The gateway runs as a service inside your network, the AI model runs separately, and the same
evaluation tools re-measure it on your own consented or synthetic samples.
