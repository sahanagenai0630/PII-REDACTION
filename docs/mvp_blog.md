# How a small model lets you use a big one safely

GenAI Protos · R&D blog · December 2026

Every company wants to point a frontier AI at its customer messages. Summarise this complaint, draft a reply
to that claim, tell me how angry this reviewer is. The trouble is what those messages contain: names, phone
numbers, card and account numbers, home addresses. Sending them to an outside service is exactly what
privacy laws such as the GDPR and India's DPDP Act make risky.

Our answer, **Privacy Gateway**, uses a small model to protect the use of a big one.

## The idea in one line

Before anything leaves the company, a filter inside the network replaces every personal detail with a
placeholder. The outside AI works on `[NAME_1]` and `[CARD_1]`, and the real details go back into its answer
inside the company.

```
You write:   I'm Rebecca Stone, card ending 4417, call me on (415) 555-0134.
The AI sees: I'm [NAME_1], card ending [CARD_1], call me on [PHONE_1].
You get:     Dear Rebecca Stone, we will call you on (415) 555-0134 today.
```

## Three models, three jobs

**1. A compact name-and-address model, on a normal CPU.** Rules are brilliant at ID numbers: they can check a
card number's Luhn digit or an Aadhaar's Verhoeff digit exactly. What rules cannot do is recognise that
"Rebecca Stone" is a person and "Maple Avenue" is a place. For that we use GLiNER, an open model of about
300 million parameters (1.1 GB) that runs on an ordinary laptop with no internet connection. It finds names and
addresses; the rules find the numbers; where they overlap, both are hidden. Because GLiNER takes its labels
at run time, we also pass it the description of a company's own words ("internal account types"), and it
finds similar words without any retraining.

**2. A small local AI for a second look.** When the name model is unsure, a small Qwen3.5 model running in
Ollama on the same machine gets a short window of text around the doubtful words and answers one question in
a fixed format: is this personal, and what kind? If it times out or answers in the wrong shape, the words
stay hidden. The same local model can also answer the user's request end to end, so for the most sensitive
work nothing leaves the building at all.

**3. The frontier AI, which only ever sees placeholders.** The outside AI does what it is best at: reading,
reasoning and writing. We tell it to keep every placeholder exactly as written, then check its answer: a
placeholder it invented is flagged and never filled in, and any ID number, phone or email it made up is
removed.

## Why a small model, and not just a bigger one?

- **It never needs the internet.** The detector can run on a locked-down network, which is the whole point.
- **It is fast enough to feel instant.** Details light up the moment text is pasted.
- **It is measured against something simpler.** Every result is reported next to plain rules, so a gain is
  a gain we can show.

On 392 sealed synthetic letters in six languages, in wording it had never seen, the hybrid of rules and the
small model hid **93.1%** of personal details against **68.7%** for rules alone, and cut the personal values
that would reach the AI from **413 to 51**. On 300 mixed reviews and complaints in US and UK formats, the
product hides **96.0%**, against **27.9%** for rules.

## Safety that does not depend on the model being perfect

No detector is perfect, so the product is built to fail safe:

- **Unsure means hidden.** Anything doubtful is masked, and the item waits for a person if needed.
- **A final check on what actually leaves.** The exact outgoing text is scanned again; any recognisable ID
  number blocks the request. In our tests it blocked 10 of 10 values planted past detection.
- **Answers must show their evidence.** Each mood judgement has to quote words that are really in the text,
  or it is dropped.
- **Real details are a privilege.** Only permitted staff get them back, and every restore is logged.

## Where people use it

In the web app, a person pastes a message, a PDF or a spreadsheet and taps what the AI should do. In the
browser, our extension protects ChatGPT, Gemini, Copilot, Claude and any other chat site the moment they press
Send, keeping one numbering per chat, so `[NAME_1]` is the same person from the first message to the last.

## Worth knowing

All of our data is synthetic, so these results are not evidence of performance on real customer traffic.
Placeholders are still personal data under the GDPR, because they can be reversed; the encrypted vault is a
design choice, not a compliance claim. Indirect identifiers, such as a rare job title plus a small town, are
out of scope. New ID formats or content types need re-testing.

**Want to use AI on your customer data, safely?** Let's explore your idea at genaiprotos.com.
