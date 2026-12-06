# Using a small model to make a big AI safe for customer data

GenAI Protos · R&D blog · December 2026

Most companies we talk to want to use a frontier AI on their customer messages: summarise a complaint, draft
a reply to a claim, tell how upset a reviewer is. The problem is what is inside those messages. Names, phone
numbers, card and account numbers, home addresses. Laws like the GDPR in Europe and the DPDP Act in India
make it risky to send that to an outside service.

We built Privacy Gateway to deal with this. It uses a small model, running inside the company, so that staff
can safely use a big one outside it.

## How it works

Before anything leaves the company, a filter inside the network replaces each personal detail with a
placeholder. The outside AI works with `[NAME_1]` and `[CARD_1]`, and the real details are put back into its
answer once it is back inside.

```
You write:    I'm Rebecca Stone, card ending 4417, call me on (415) 555-0134.
The AI sees:  I'm [NAME_1], card ending [CARD_1], call me on [PHONE_1].
You get:      Dear Rebecca Stone, we will call you on (415) 555-0134 today.
```

## Three models, each with a different job

**A small name-and-address model on a normal CPU.** Rules work well for ID numbers, because they can check a
card's Luhn digit or an Aadhaar's Verhoeff digit exactly. What they cannot do is tell that "Rebecca Stone" is
a person and "Maple Avenue" is a place. For that we use GLiNER, an open model of about 300 million
parameters (1.1 GB) that runs on an ordinary laptop with no internet connection. GLiNER finds the names and
addresses, the rules find the numbers, and where the two overlap, both are hidden. GLiNER takes its labels at
run time, so we also pass it the description of a company's own terms (say, "internal account types") and it
finds similar words without retraining.

**A small local AI.** A Qwen3.5 model runs in Ollama on the same machine. It can answer a request completely
by itself, so the most sensitive work never has to leave the building. It can also be switched on to take a
second look when the name model is unsure: it gets a short piece of text around the doubtful words and
answers one fixed question, whether this is personal and what kind. If it times out or answers in the wrong
format, the words stay hidden.

**The outside AI, which only sees placeholders.** The outside AI does the reading, reasoning and writing. We
ask it to keep every placeholder exactly as written, and then we check its answer. A placeholder it made up
is flagged and never filled in, and any ID number, phone number or email it invented is removed.

## Why a small model?

The detector has to run on a locked-down network with no internet, and a model this size does. It is also
fast: on a laptop CPU it takes well under a second per message (about 0.6 s), so details are highlighted almost as soon as
the text is pasted. And we always measure it against plain rules, so any gain we claim is one we can show.

On 392 sealed synthetic letters in six languages, in wording it had never seen, rules plus the small model
hid **93.1%** of personal details, against **68.7%** for rules alone. The personal values that would have
reached the AI dropped from **413 to 51**. On 300 mixed reviews and complaints in US and UK formats, the
product hides **96.0%**, against **27.9%** for rules.

## When the detector misses something

No detector catches everything, so the product is designed to fail safe:

- If the detector is unsure about something, it is hidden, and if needed the request waits for a person to
  check it.
- The exact text that is about to leave is scanned once more, and any recognisable ID number stops it. In our
  tests this blocked 10 out of 10 values we planted past detection.
- When the AI judges the mood of a message, it has to quote words that are actually in the text, or that
  judgement is dropped.
- Only permitted staff get the real details back, and every restore is logged.

## Where people use it

In the web app, someone pastes a message, a PDF or a spreadsheet and taps what they want the AI to do.

The bigger change is the browser extension. A lot of people already use AI chat sites at work, and they paste
in whatever they are working on. The extension lets them carry on exactly as before. They type in ChatGPT,
Gemini, Copilot or Claude, or any other chat site added with one tap, and when they press Send the company's
gateway swaps the personal details for placeholders before the message leaves the browser:

```
They type:     My colleague Arjun Mehta will call from +91 98201 44551.
The AI gets:   My colleague [NAME_2] will call from [PHONE_2].
```

The whole chat shares one numbering, so `[NAME_1]` is the same person from the first message to the last.
When the AI answers, they right-click the answer (or paste it into the extension) and the real details come
back, but only for staff who are allowed to see them. If the gateway cannot be reached, the message is simply
not sent. And the extension only ever talks to the company's own gateway, never to us or anyone else.

## Worth knowing

All our data is synthetic, so these results are not evidence of how it performs on real customer traffic.
Placeholders are still personal data under the GDPR, because they can be reversed; the encrypted vault is a
design choice, not a compliance claim. Indirect identifiers, such as a rare job title plus a small town, are
out of scope. New ID formats or types of content need re-testing.

**Want to use AI on your customer data, safely?** Let's explore your idea at genaiprotos.com.
