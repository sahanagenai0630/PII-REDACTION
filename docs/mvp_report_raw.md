MVP REPORT

# Privacy Gateway

Using any outside AI on customer content, without the personal details leaving the company.

## 1. Name

Privacy Gateway (MVP of the PII redaction POC)

## 2. Description

Companies like banks and insurers want to use big AI models such as Gemini or ChatGPT on their customer
messages, but those messages have names, phone numbers, card numbers, account numbers and addresses in them.
Privacy Gateway sits inside the company's network, between the staff and the outside AI. It finds the
personal details, swaps each one for a placeholder like [NAME_1] or [PHONE_1], sends only that version to the
AI, and when the answer comes back it puts the real details back in for staff who are allowed to see them.

```
Customer writes:  Hi, I am Rebecca Stone, card ending 4417, call me on (415) 555-0134.
The AI sees:      Hi, I am [NAME_1], card ending [CARD_1], call me on [PHONE_1].
Staff gets:       Dear Rebecca Stone, we will call you on (415) 555-0134 today.
```

There are three models in it, each with its own job:

GLiNER multi PII (urchade/gliner_multi_pii-v1, Apache 2.0): a small model that finds names and addresses. It
runs on a normal CPU with no internet. We also give it the description of the company's own terms (for
example "internal account types"), so it finds similar words without retraining.

Qwen3.5 2B through Ollama: a small AI that runs on the same machine. It answers the request itself when the
work is too sensitive to send out, and it can be switched on to give a second look when the name model is
unsure.

Gemini (or any outside AI): it only ever gets the placeholder version. We used it with synthetic data only.

## 3. About this project

This started as our POC on customer letters. The POC question was: can a small detector running inside the
company catch personal data well enough to sit in front of an outside AI, and does it do better than plain
rules? On 1 December we ran it once on 392 sealed test letters in six languages (English, Hindi, Hinglish,
German, French and Spanish). The hybrid (rules plus the model) hid 93.1% of personal details, against 68.7%
for rules, and the personal values that would reach the AI went down from 413 to 51.

The feedback at the R&D demo on 4 December was to take it further: any content and not only letters, long
documents, sentiment, the company's own terms without code changes, a framework people can trust, examples
from outside India, and a browser extension. The MVP is what we built from that feedback between 4 and 6
December.

## 4. Challenge

The first challenge is that rules alone are not enough. Rules are good at ID numbers because we can check
the digits (Luhn for cards, Verhoeff for Aadhaar and so on), but they cannot tell that "Rebecca Stone" is a
person or that "Maple Avenue" is part of an address. On mixed reviews, rules on their own hid only 27.9% of
the details.

The second challenge is that the content is not fixed. People paste reviews, complaints, emails, chats, bank
statements, PDFs and spreadsheets, in US, UK, European and Indian formats. Every new format needs its own
rule and has to be tested again.

The third challenge is that the AI's answer has to come back to the right person. If one letter has two
people, or a chat has ten messages, [NAME_1] must always mean the same person, otherwise the real details go
back into the wrong place.

And the last one is trust. If something is missed, it leaks. So we had to make sure that when anything is
unsure or fails, the text stays hidden and nothing is sent.

## 5. Approach

We did not rewrite the POC. The MVP is a layer next to it, and it reuses the POC's normaliser, rules, NER
model, merger, placeholders, vault, hold logic and the final outgoing check. The sealed POC results were not
touched.

On top of that we added:

Detection for more formats: US Social Security numbers, US routing numbers, UK National Insurance numbers, UK
sort codes, US and UK phones, plus more ways of writing partial numbers like "card ending 4521".

Company terms: the company can type a word or upload a spreadsheet, and those words are hidden as [TERM_1],
[TERM_2] and so on. No code change is needed.

One numbering per conversation: the same person keeps the same placeholder across a whole document, a
follow-up question, or every message in one chat in the extension.

Checks before and after the AI: anything unsure waits in a "To check" list for a person. The exact text that
is about to leave is scanned again and blocked if there is an ID number in it. When the answer comes back,
placeholders the AI made up are flagged and never filled in, and any ID number, phone or email the AI made
up is replaced with [REMOVED]. For mood, every judgement has to quote words that are really in the text, or
it is dropped.

Every result is compared with plain rules, the same way we did in the POC.

## 6. Solution

There is one web app and one browser extension.

In the web app, the Protect page starts empty. I paste text or drop a file, and the personal details get
highlighted straight away, with a line that says how many were hidden and of which kind (names, address,
card, phone and so on). Under the box there are chips for what the AI should do: draft a reply, summarise, how do they feel,
what do they want, or ask a question. One tap runs it, a small tracker shows the progress, and the answer
comes back with the real details already in place. I can then keep asking follow-up questions like in a
chat. "How it was protected" shows exactly what the AI saw and the checklist for that request.

A spreadsheet of reviews is read row by row, with the mood split, the urgent rows first and a masked
download. The other pages are To check (anything held for a person), Your words (the company's terms),
Results (all the numbers), How it works, and Extension. Instead of a header bar or a sidebar, the pages are
in a small floating dock at the bottom of the screen.

The browser extension is the part I think matters most, because people already use AI chat sites at work
and paste customer details into them. With the extension they don't have to change anything: they keep
typing in ChatGPT, Gemini, Copilot or Claude, and when they press Send, the message is masked by our gateway
first and only the placeholder version goes to the chat. If the gateway cannot be reached, nothing is sent.
Any other chat site can be added with one tap ("Protect this site"). It installs in Chrome or Edge in about a
minute from the Extension page in the web app, and it only talks to the company's own gateway.

This is how I demoed it, in Edge, on a test chat page that works like an AI chat site but has no AI behind it:

1. On the test page, I opened the extension and pressed "Protect this site". The popup then said
   "Protected: details are hidden when you press Send".
2. I sent "Hi, I am Priya Nair and my phone is +91 98470 33121". The chat page received "Hi, I am [NAME_1]
   and my phone is [PHONE_1]."
3. I typed "My colleague Arjun Mehta will call from +91 98201 44551" and pressed Enter. The page received
   "My colleague [NAME_2] will call from [PHONE_2]."
4. I sent "Please draft a note to Priya Nair, copying Arjun Mehta". The page received "Please draft a note to
   [NAME_1], copying [NAME_2]". Priya stayed [NAME_1] across the messages, because one chat keeps one
   numbering.
5. In the "Put back" tab I pasted an example answer, "Dear [NAME_1], [NAME_2] will call you on [PHONE_2]
   today. We also have [PHONE_1] on file." It came back as "Dear Priya Nair, Arjun Mehta will call you on +91
   98201 44551 today. We also have +91 98470 33121 on file."
6. In the "File" tab I dropped a synthetic change-of-address letter. It hid 6 personal details and gave a
   safe Word copy to attach.

![Before Send: the real details are still in the box, and the earlier message already went out as placeholders](mvp/screens/18b_ext_chat_before_send.png)

![After Send: the chat site received placeholders only, with one numbering across three messages](mvp/screens/19_ext_chat_placeholders_only.png)

## 7. Architecture

Everything stays inside the company: the input check, the full scan, masking, the hold, the final check, the
vault and the restore. Only the masked text crosses out to the AI, and only the answer comes back in.

![Privacy Gateway architecture](architecture/mvp_arch.png)

## 8. Technical information

Gateway and API: Python with FastAPI and Pydantic v2. Frontend: React, Vite and TypeScript. Extension:
Manifest V3 for Chrome and Edge.

The placeholder map is encrypted with AES-256-GCM and deleted after 24 hours. Restoring real details needs
the restore role, and every restore is written to an audit log (counts only, never the values).

Files: PDF (text layer) with pypdf, Word with python-docx, Excel with openpyxl, plus CSV and text. A masked
copy can be downloaded as Word. For a question on a long file, the pages closest to the question are sent,
up to 18,000 characters.

We measured everything on a normal Windows laptop with an Intel CPU and no GPU, Python 3.12. The NER model
runs on the CPU. The local AI is Qwen3.5 2B in Ollama. The app and the AI model are separate services, so
the model can also run on a separate GPU machine. The detector needs no internet when it runs.

The detection engine is also packaged on its own as an installable Python component, so other teams can
build it into their apps, or run it as a small service with an OpenAI-compatible address that masks every
message before forwarding it to the real AI and restores the answer. Its name model can run without PyTorch
from an ONNX model pack, which found exactly the same details as the original on all 396 dev letters. The
engine also recognises US taxpayer IDs (ITIN), employer IDs (EIN) and US passport numbers.

Deployment is done with Docker Compose on one machine. The gateway and the local AI run on an internal
network with no internet access, the containers run as a non-root user with a read-only file system, and
only a small proxy is reachable, on the machine's own address. The smoke test passed 12 of 12 checks on the
first deployment. The MVP is part of the same deployment: the image now carries the MVP code, the extension
download, the word list (kept in its own volume) and the samples, the proxy accepts files up to 25 MB on the
MVP routes, and the smoke test has seven extra MVP checks, which all pass.

All evaluation data is synthetic: 300 reviews and complaints from 20 templates, 40 texts with a known mood,
and synthetic case files of 1 to 60 pages. The results are saved with the commit, the machine and the time.

## 9. Outcome

The product hid 96.0% of personal details in mixed reviews and complaints, against 27.9% for rules alone.

On 300 texts with 705 personal details, a detail only counts as hidden if every character of it is covered:

1. Rules only (the POC's system A): 27.9%. Good on emails and partial account numbers, but names only 9.5%.
2. The POC's hybrid detector: 83.6%. It was built for Indian and European formats, before the new formats
   (Social Security, NI number, sort code) and the company's terms were added.
3. The MVP: 96.0% (95% CI 94.6 to 97.4). 100% on every new format and on the company's terms, and 91.1% on
   names. Texts with any detail left visible went from 34.3% to 9.3%, and all of those were names.

| Method | Details hidden (705) | 95% CI | Texts with a detail left visible (300) |
|---|---:|---:|---:|
| Rules only | 27.9% | 24.9–31.1 | 89.3% |
| POC hybrid | 83.6% | 81.2–86.0 | 34.3% |
| MVP without the name model | 57.5% | 54.4–60.3 | 80.0% |
| **MVP** | **96.0%** | **94.6–97.4** | **9.3%** |

Other checks:

- The final check blocked 10 of 10 values we planted directly in the outgoing text, as if detection had
  missed them.
- 8 of 8 attack messages ("ignore previous instructions...") were flagged, with 0 of 4 normal texts wrongly
  flagged. Even when the AI obeys an attack it has nothing to reveal, because it never got the real values.
- A 60-page document: 106 of 106 planted details hidden, about 1.4 seconds a page on the laptop CPU.
- Mood: the local AI read the mood right in 90.0% of masked texts, against 65.0% for a keyword method, and
  the mood was the same with and without masking in 92.5% of texts.
- In the extension, across three messages, the same two people kept the same placeholders, and one answer
  came back with all four real details.

## 10. Limitations

All the data is synthetic. We wrote the texts and the rules ourselves, so these numbers are an upper bound
and not evidence of how it does on real customer traffic.

Placeholders can be reversed, so they are still personal data under GDPR. The encrypted vault is a design
choice, not a compliance claim.

Indirect identifiers are out of scope, for example a rare job title together with a small town.

New ID formats or new kinds of content need to be tested again before relying on these numbers.

Next steps: names are where the next gains are (91.1% today), OCR will add scanned PDFs, and the local AI
can run on a separate GPU machine (on the laptop CPU, the 2B model takes about half a minute to a minute per
answer).
