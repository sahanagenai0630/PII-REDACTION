# The chat profile

Privacy Gateway holds a text back when it is not sure the masked text is clean. The hold rules were
built and evaluated on customer letters. On short chat and agent prompts the same rules hold a lot of
harmless traffic: a prompt that mentions today's date or an order number waits for a person.

The `chat` profile is an opt-in setting that removes the most common of these false alarms. The
default profile is `letters`. It is the evaluated behaviour and nothing in this document changes it.

## Choosing a profile

| Where | How |
| --- | --- |
| Python | `Gateway(hold_profile="chat")` |
| HTTP service | `PG_HOLD_PROFILE=chat` |
| Engine functions | `detect(..., profile="chat")`, `hold.decide(..., profile="chat")`, `hold.leftover_scan(..., profile="chat")` |

Leave the setting out and you get `letters`. A name other than `letters` or `chat` raises
`ValueError`; the gateway never guesses a profile.

Use `letters` for letters, emails, documents and anything else that resembles what was evaluated.
Use `chat` for short prompts typed by people or produced by agents and tools, after you have read
"What you give up" below.

## What the chat profile changes

### 1. The leftover scan ignores two kinds of digit run

After masking, the leftover scan looks for anything risky that is still visible. One of its rules
holds any run of eight or more digits. Under `chat` two kinds of run are skipped:

- **ISO dates and timestamps written with separators.** `2026-12-07`, `2026-12-07 14:30:00`,
  `2026-11-30T09:15:42Z`, `2026-11-30T09:15:42.123456+05:30`. The date must exist (no month 13, no
  30 February) and the time must be a time.
- **Digits glued by a hyphen to a neutral prefix.** `ORD-20261207`, `INV-2026-000184`,
  `tkt-88213455`. The neutral prefixes are a fixed allow list of words that name a thing, not a
  person: `ord`, `order`, `inv`, `invoice`, `ref`, `tkt`, `ticket`, `po`, `rma`, `sku`, `job`,
  `build`, `bug`, `issue`, `task` (any case; `NEUTRAL_PREFIXES` in `privacy_gateway/engine/hold.py`).

These are still held under `chat`:

- any bare run of eight or more digits (`20261207`, `1765065600`, `448120996312`);
- an ISO date with a date-of-birth cue before it (`born 1988-04-03`, `DOB: 1988-04-03`);
- a run behind any prefix that is not on the allow list (`Acc-5010...`, `DL-0420...`, `MRN-4829...`,
  `emp-2345...`, `card-4111...`, `aadhaar-2345...`). The list names what is let through, not what is
  held, because a list of identifier prefixes could never be complete;
- a prefixed run that has spaces inside (`ORD-1234 5678 9012 3456`), or whose prefix is a single
  letter (`X-12345678`);
- every other leftover kind: PAN shapes, email- and UPI-like strings, a capitalised word after a
  title, card- and Aadhaar-length numbers that fail their checksum.

The chat profile never holds a text that `letters` lets through.

### 2. A stricter language guess

When no language is given, the gateway guesses one. The letters guess matches word fragments, which
is fine for a full letter. On a one-line prompt a single accidental hit decides: `Write a haiku
about spring.` is taken for Hinglish because of `hai` in `haiku`, and a Hinglish text with no name in
it is held.

`guess_lang_chat` matches whole words only. A language other than English needs at least two
different words from its list, and more of them than English has. English wins ties. Any Devanagari
character still means Hindi. If you know the language, pass it; then no guess is made.

### 3. Hybrid detector only: fewer model false alarms

These apply to the hybrid detector (rules plus model). The rules detector finds the same things
under both profiles.

- A model `EMAIL` or `UPI` span with no `@` in it is dropped (`welcome email`). The rules find
  every address that does have one.
- A model `NAME` span that is one of these words is dropped: you, user, users, team, students,
  people, developer, customer, email, address (with or without a leading article). So is a count
  and one lower-case noun (`3 students`, `ten developers`). `Team Lead Asha`, `User Kumar` and
  `3 Musketeers` are kept.
- A rule address that swallows a sentence is dropped. The address rule reaches back from a postcode
  to the start of the sentence. In a letter that is the address line. In a one-sentence message it
  can be the whole message, and name, phone number and IBAN end up inside one `[ADDRESS_1]`
  placeholder. Under `chat`, when the model also found an address there, the rule's span is dropped
  if it contains another detected span of a different type or is more than 2.5 times as long as the
  model's address. The model's address and every other span stay.

## Measurement

Sixty made-up prompts: 40 with no personal data (questions, code, tool results with timestamps,
order and ticket numbers, a few prompts in German, French, Spanish and Hinglish) and 20 with
synthetic personal data. They are in `tests/usability/prompts.py`. Each prompt is one message, sent
the way a `Gateway` sends it: guess the language, detect, mask, decide.

| Detector | Profile | Clean prompts held | Personal prompts held | Listed value visible and not held |
| --- | --- | --- | --- | --- |
| rules | letters | 12 of 40 | 4 of 20 | structured: 0, names: 7 prompts |
| rules | chat | 2 of 40 | 1 of 20 | structured: 0, names: 8 prompts |
| hybrid | letters | 15 of 40 | 3 of 20 | 0 |
| hybrid | chat | 4 of 40 | 2 of 20 | 0 |

A held clean prompt is a false alarm. Held rate on clean prompts: rules 30% under `letters` and 5%
under `chat`; hybrid 37.5% under `letters` and 10% under `chat`.

How to read the last column:

- With the **hybrid** detector no listed value (structured or name) was both visible and let
  through, under either profile.
- With the **rules** detector no structured value (number, email, date of birth) was both visible
  and let through, under either profile. Names are different. The rules detector finds a name only
  after a cue such as "my name is" or "Mr". In 7 of the 20 personal prompts a name or street address
  without a cue stayed visible and the prompt was not held. That is a property of the rules
  detector under both profiles, not of the chat profile. Under `chat` it is 8 prompts: one tool
  result carried a name and an ISO timestamp, and under `letters` the timestamp happened to hold it.
  Use the hybrid detector when prompts can contain names.

What is still held on clean prompts under `chat`:

- both detectors: a bare 8-digit batch number and a bare 12-digit transaction reference (2 prompts);
- hybrid only: 2 prompts where the model tagged an ordinary noun as a name with a score in the
  uncertain band (`new students`, `client`).

The numbers are pinned in `tests/usability/test_chat_prompts.py`, prompt by prompt. To reproduce:

```
.venv/bin/python -m tests.usability.measure rules
PII_MODEL_PACK=models/packs/gliner-multi-pii-v1-fp16 .venv/bin/python -m tests.usability.measure hybrid
```

Measured on 7 December 2026 on one laptop: Intel Core i7-8665U (8 logical CPUs), 14 GB RAM, Ubuntu
26.04, Python 3.11.15, onnxruntime 1.32.0, model pack gliner-multi-pii-v1 1.0.0 (fp16). Sixty
prompts are a small sample written by the people who built the profile. Treat the rates as an
indication and measure on your own traffic before relying on them. The hybrid numbers depend on
model scores and have not been checked on other CPUs or operating systems (untested).

## Over-masking that remains

Masking something harmless does not leak anything, but the LLM sees a placeholder where a word
was, and the answer can suffer. With the hybrid detector, clean prompts with at least one masked
word: 11 of 40 under `letters`, 7 of 40 under `chat`. The rules detector masked nothing in the 40
clean prompts.

Examples that are still masked under `chat` (hybrid):

| Prompt | What is masked | As |
| --- | --- | --- |
| Give me a regular expression that matches a UK postcode. | `UK postcode` | ADDRESS |
| What should the address field of a signup form validate? | `address` | ADDRESS |
| A class of 30 students needs 4 pencils each. | `class of 30 students` | NAME |
| Write a welcome email for new students joining the course. | `new students` | NAME |
| ... how should a client react? | `client` | NAME |
| Mujhe ek chhoti si kahani sunao. | `Mujhe` | NAME |
| Shipment REF-2026-11873 left the warehouse on 2026-12-01. | `2026-12-01` | DOB |

Examples that `letters` masks and `chat` does not: `users`, `The team`, `developer`, `people` as
NAME, and `welcome email` as EMAIL.

## What you give up

The chat profile lets through text that `letters` would hold. Know these before you switch:

- An ISO date that is a date of birth but has no cue word before it (`1988-04-03` alone in a tool
  result) is not held under `chat`. If the detector did not mask it, it is sent.
- A personal number written behind a neutral letter prefix (`REF-9845012763`) is not held under
  `chat` if the detector did not mask it.
- When a rule address is dropped, the words between the model's spans become visible. Every
  detected span is still masked.
- Under `letters`, a date or reference number in a prompt sometimes holds a prompt that also
  carries something the detector missed. That accidental safety net is gone under `chat`.

The profile does not change what is evaluated. The published recall, precision and leak figures
were measured on letters with the `letters` profile. No evaluation of the `chat` profile on a
labelled data set has been done (untested); the table above is the only measurement.
