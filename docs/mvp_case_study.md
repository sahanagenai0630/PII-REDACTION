# Privacy Gateway: Using Any AI Without Giving Away Personal Details

December 2026

Internal R&D project — Data privacy for generative AI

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

GenAI Protos built Privacy Gateway, a filter that runs inside a company's own network and sits between its
staff and any outside AI. It finds the personal details in a letter, review, email, chat message, PDF, Word
file or spreadsheet, replaces each one with a placeholder such as `[NAME_1]`, and sends only the placeholders
to the AI. When the answer comes back, the real details are put back in for staff who are allowed to see
them.

The work started as a proof of concept on customer letters. On 392 sealed synthetic letters in six languages,
written in wording the system had never seen, it hid 93.1% of personal details, against 68.7% for plain rules.
The number of personal values that would have reached the AI fell from 413 to 51. We then turned it into a
product that takes any text or file, answers follow-up questions and keeps a company's own terms private.
Its browser extension brings the same protection into ChatGPT, Gemini, Copilot, Claude and other chat sites:
people type as usual, and the details are swapped for placeholders when they press Send. On 300 mixed reviews
and complaints in US and UK formats, the product hides 96.0% of personal details, against 27.9% for rules
alone. It is deployed with Docker on one workstation, and the detection engine also comes as an installable
component, so other apps can build it in or simply point their AI address at it.

## 01 Problem Statement

Banks, insurers and retailers want to use frontier AI models on customer messages, but these messages carry
names, phone numbers, card and account numbers and home addresses. India's DPDP Act and the EU's GDPR make it
risky to send that data to an outside service, and cloud redaction tools have to receive the data before they
can hide it.

To use outside AI on this kind of content, a company needs:

- A filter that runs inside its own network, so the real details stay there
- Coverage for whatever its staff paste or upload, and not just one kind of letter
- A way to keep its own terms private (product names, project names, staff codes) without changing code
- Protection inside the AI chat sites people already use, with no change to how they work
- A record of what was found, how confident the check was, and what was actually sent
- A fair comparison with the simpler option, which is plain rules

## 02 Our Approach

The design follows one principle: the AI receives placeholders and nothing else. If a check is unsure or
fails, the message is not sent.

- **Detection:** rules check ID numbers digit by digit, including their check digits (Indian, EU, US and UK
  formats, and partial numbers such as "card ending 4521"). GLiNER, a small name-and-address model that runs
  on CPU, finds names and addresses. The company's word list is matched exactly, and GLiNER also picks up
  words similar to the ones on the list, with no retraining.
- **Placeholders:** the same person gets the same placeholder across a whole document, a follow-up
  conversation, or every message in one extension chat, so each detail in the answer goes back to the right
  person.
- **Checks before and after the AI:** anything uncertain waits for a person to look at it. The exact text
  that is about to leave is scanned again and blocked if it contains an ID number. The AI's answer is
  checked for placeholders it made up and for invented numbers, and every mood judgement must quote the
  original text.
- **A report on every request:** a short checklist in plain words showing what was scanned, what found each
  detail, how confident it was, what was sent, and who saw the real details.
- **Simple to use:** details are highlighted as soon as text is pasted, one tap sends the request, and the
  answer appears first, with the checks one tap away.
- **Compared with rules every time:** each evaluation shows the rules-only result next to ours.

### The browser extension: protection where people already work

Many staff already use AI chat sites at work and paste in what they are working on. The extension protects
them there, with no new tool to learn. In ChatGPT, Gemini, Copilot and Claude, pressing Send (the button or
Enter) first has the company's gateway swap the personal details for placeholders, and only then sends the
message. Any other chat site can be added with one tap. If the gateway cannot be reached, nothing is sent.

- **Install:** download it from the web app and load it in Chrome or Edge in about a minute, or IT installs it
  for everyone through browser policy.
- **One numbering per chat:** the same person keeps the same placeholder in every message of a chat, so one
  answer can be restored in one go.
- **Files and pages:** a PDF, Word, Excel or CSV file becomes a safe Word copy to attach, and the text of an
  open page (an email, for example) can be masked too.
- **Real details back:** right-click the AI's answer, or paste it into the popup. Only permitted staff get the
  real details, and every restore is logged.
- **Talks only to the company's gateway:** nothing is sent to GenAI Protos or anyone else.

### From proof of concept to product

| | Proof of concept | Product today |
|---|---|---|
| Content | Customer letters | Any text, PDF, Word, Excel, CSV, spreadsheets of reviews |
| Where | One web app | Web app, and a browser extension on AI chat sites |
| What the AI does | Summarise, classify, draft a reply | Also mood with quotes, questions, and follow-up questions |
| Company terms | None | Type a word or upload a spreadsheet |
| ID formats | India and EU | Also US and UK |
| Proof | Results page | A check report behind every answer |
| Other apps | None | An installable engine, or a drop-in service with an OpenAI-compatible address |

### System Architecture & Flow

Every request takes the same path inside the company: input check, a scan of the full text, masking, a hold
if anything is uncertain, a final check, and only then the AI. The answer is checked when it comes back, and
the real details are restored only for permitted staff.

![Figure 1 — Privacy Gateway: what stays inside the company, and the one line that only placeholders cross](architecture/mvp_arch.png)

## 03 Outcome

The product hid 96.0% of personal details in mixed reviews and complaints, against 27.9% for rules alone.

- 93.1% of personal details hidden in unseen letters in the proof of concept (392 sealed letters, six
  languages), against 68.7% for rules, at 96% precision.
- 88% fewer personal values would have reached the AI than with rules: 51 instead of 413.
- 96.0% of personal details hidden in 300 mixed reviews and complaints (705 details, US and UK formats),
  against 27.9% for rules alone and 83.6% for the proof-of-concept detector.
- 100% on every new format: US Social Security numbers, routing numbers, UK National Insurance numbers, sort
  codes and the company's own terms.
- 10 of 10 values blocked by the final check when we planted them in outgoing text, as if detection had
  missed them.
- 106 of 106 planted details hidden in a 60-page document, at about 1.4 seconds a page on a laptop CPU.
- Mood read correctly in 90.0% of masked texts by the local AI, against 65.0% for a keyword method. Masking
  changed the mood in only 7.5% of texts (same mood in 92.5%).
- In the extension, the chat site received placeholders only in every message, whether it was sent with the
  button or the Enter key. The same two people kept the same placeholders across three messages, and one
  answer came back with all four real details in place.

### Hiding personal details, by method (300 texts, 705 details)

| Kind of detail | n | Rules only | POC detector | **Product** |
|---|---:|---:|---:|---:|
| Names | 315 | 9.5% | 91.1% | **91.1%** |
| Phones (US, UK) | 90 | 2.2% | 100% | **100%** |
| Emails | 75 | 100% | 100% | **100%** |
| Addresses (US, UK) | 45 | 33.3% | 100% | **100%** |
| Company terms | 30 | 0% | 6.7% | **100%** |
| US Social Security numbers | 30 | 0% | 0% | **100%** |
| **All kinds** (95% CI) | 705 | 27.9% (24.9–31.1) | 83.6% (81.2–86.0) | **96.0% (94.6–97.4)** |
| Texts with any detail left visible | 300 | 89.3% | 34.3% | **9.3%** |

Synthetic texts only. Confidence intervals: bootstrap over texts, 1,000 resamples.

## 04 Screenshots

### The web app

The product in use, on synthetic examples.

![Screenshot 1 — Protect starts empty: paste or drop anything, or pick an example](mvp/screens/01_start_empty.png)

![Screenshot 2 — Details are highlighted as soon as the text is pasted](mvp/screens/02_details_hidden_on_paste.png)

![Screenshot 3 — After one tap, a three-step tracker shows the progress](mvp/screens/03_tracker.png)

![Screenshot 4 — The answer comes back with the real details in place](mvp/screens/04_answer_real_details.png)

![Screenshot 5 — Follow-up questions use the same placeholders](mvp/screens/05_follow_up.png)

![Screenshot 6 — How it was protected: what the AI actually saw](mvp/screens/06_what_the_ai_saw.png)

![Screenshot 7 — A spreadsheet of 40 reviews, read row by row](mvp/screens/08_spreadsheet_rows.png)

![Screenshot 8 — A bank statement summarised without its details leaving](mvp/screens/09_bank_statement_summary.png)

![Screenshot 9 — To check: uncertain items wait for a person](mvp/screens/11_to_check.png)

![Screenshot 10 — The company's own terms, hidden like any personal detail](mvp/screens/12_your_words.png)

![Screenshot 11 — Results, always shown next to plain rules](mvp/screens/13_results.png)

### The browser extension, step by step

Run in Edge on a test chat page that works like an AI chat site (no AI behind it), with synthetic details.

![Screenshot 12 — Step 1: on a new chat site, one tap on Protect this site](mvp/screens/17_ext_popup_protect_site.png "7")

![Screenshot 13 — Step 2: the person types as usual; the real details are still in the box](mvp/screens/18b_ext_chat_before_send.png)

![Screenshot 14 — Step 3: after Send, the chat site received placeholders only, with one numbering across three messages](mvp/screens/19_ext_chat_placeholders_only.png)

![Screenshot 15 — Step 4: Put back turns an example answer into one with all four real details in the right places](mvp/screens/20_ext_put_back.png "7")

![Screenshot 16 — Step 5: a file made safe in the popup, 6 personal details hidden, ready to attach](mvp/screens/21_ext_file.png "7")

## 05 Tech Stack & Ecosystem

The whole system runs on one ordinary machine inside the company. Only the call to the AI goes out, and it
carries placeholders only.

| Layer | What we used |
|---|---|
| Gateway and API | Python 3.11, FastAPI, Pydantic v2 |
| Detection | Rules with check digits (Verhoeff, Luhn, mod 97, ABA and others); GLiNER name-and-address model on CPU, on PyTorch or as a lighter ONNX model pack with the same results |
| Packaged engine | The detection engine is one installable Python package (`privacy-gateway`) that other apps can embed, or run as a drop-in service with an OpenAI-compatible address |
| Local AI | Qwen3.5 2B through Ollama, thinking off, fixed answer format |
| Outside AI | Gemini through its OpenAI-compatible endpoint, with synthetic data only |
| Vault | Placeholder map encrypted with AES-256-GCM, deleted after 24 hours |
| Files | pypdf, python-docx, openpyxl |
| Web app | React, Vite, TypeScript, plain CSS modules, GenAI Protos brand |
| Browser extension | Chrome and Edge, Manifest V3; talks only to the company's own gateway |
| Deployment | Deployed with Docker Compose on one workstation and tested (12 of 12 smoke checks, plus the MVP checks). The detector and local AI run on an internal network with no internet access |
| Evaluation | Our own scorer with bootstrap intervals, with the rules-only baseline in every run |

## 06 Limitations

- All data is synthetic. Every letter, review and file was generated by our own code, and the same team
  wrote both the texts and the rules, so the numbers are best read as an upper bound. They are not evidence
  of how it performs on real customer traffic.
- Placeholders are still personal data under GDPR, because they can be reversed. The encrypted vault is a
  design choice, not a compliance claim.
- Indirect identifiers are out of scope. A rare job title together with a small town can still point to one
  person.
- New ID formats or new kinds of content need re-testing before these numbers can be relied on.
- Names are where the next improvement is (91.1% on mixed reviews). For languages, the biggest opportunity
  is Hindi in Devanagari script, and the planned step is a Hindi-capable model.

**Use AI on customer data, safely**

The same gateway can sit in front of any AI your teams use, on your own hardware. Let's explore your idea at
genaiprotos.com.

## 07 FAQs

**What is Privacy Gateway?**
A filter inside your network that hides personal details before any outside AI sees them, and puts them back
into the answer for staff who are allowed to see them.

**Does the AI ever see real data?**
It is designed to receive placeholders only. A final check blocks any recognisable ID number before a
message leaves, and anything uncertain waits for a person.

**Why not just use rules?**
Rules handle ID numbers well because they can check the digits, but they cannot tell that a word is a
person's name. On mixed reviews, rules hid 27.9% of details and the product hid 96.0%.

**Do people have to change how they use AI?**
No. With the extension, they type as usual and press Send in the AI tool they already use.

**Which AI tools does the extension work with?**
ChatGPT, Gemini, Copilot and Claude out of the box, and any other chat site after one tap on Protect this
site. It runs in Chrome and Edge.

**What happens if the gateway is down?**
Nothing is sent. The message stays in the box, so personal details never go out unprotected.

**Can it keep our own product and project names private?**
Yes. Type a word or upload a spreadsheet. No code changes are needed.

**Can GenAI Protos set this up on our systems?**
Yes. The gateway runs as a service inside your network, the AI model runs separately, and the same
evaluation tools can re-measure it on your own consented or synthetic samples.
