# Limits

What the component does not do, what was not measured, and where it is known to be weak. Read this
before relying on it.

## No guarantee

No guarantee is given that every private detail is found. Rules find what matches their patterns.
Names and addresses are found by a statistical model and can be missed. The hold logic and the
outgoing check reduce what gets through; they do not make the miss rate zero.

## Evidence is synthetic

- Every result comes from synthetic bank and insurance letters. No real data was used.
- Real letters and prompts are longer, messier and less evenly mixed. The results are not evidence of
  performance on real traffic.
- The dev split shares sentence templates with the letters the rules were written against. Its
  numbers are an upper bound.
- The sealed test split was scored once, on 1 December 2026. The team had seen an earlier test run on
  older code, so the run is not fully blind.
- The answer-quality study was a first run on 40 dev letters. Human scoring was not done.

## Measured weak spots (hybrid detector, sealed test split)

| Measure | Value |
|---|---|
| Labelled details fully masked | 93.1% |
| Names, share of characters masked | 90.7% against a 92% target: missed |
| Checksum IDs, share of characters masked | 98.8% against a 99% target: missed |
| Letters with a detail not fully masked, before review | 25.3% |
| Letters held for a person | 45% |
| Personal values that would have reached the LLM in letters that were sent | 51 (names 22, account numbers 17, card numbers 9, addresses 3) |
| Hindi (Devanagari) details masked | 68.3% |
| Hindi letters with a detail not fully masked | 86.7% |
| Hinglish letters with a detail not fully masked | 33.9% |

Where the misses come from: partial account and card numbers in phrasings the rules do not know
("the card that ends with"), and Hindi names in Devanagari.

Sources: [../results/test_results.md](../results/test_results.md),
[../results/test/report.md](../results/test/report.md),
[../results/test/privacy_run_careful.md](../results/test/privacy_run_careful.md).

## Not detected

- Passwords, API keys, tokens and other secrets.
- Card expiry dates and CVV codes.
- IP addresses and MAC addresses.
- Driver's licence numbers (India and United States) and medical record numbers.
- Health details, and other sensitive free text such as religion or political opinion.
- UK identifiers (National Insurance number, NHS number). UK formats are not covered.
- GSTIN, Indian voter ID, Indian passport and EU VAT numbers: the types exist, no detector does.
- Identifiers of countries other than India, Germany, France, Spain and the United States.
- Phone numbers spelled out in words (11.3% found in the robustness run).
- Indirect identifiers: a rare job title plus a small town can identify a person without any detail
  the component knows.
- Organisation names and places that are not addresses. They are recognised and left visible on purpose.
- Anything inside images, audio or files. These are refused, not passed through.

## Rules only

`Gateway("rules")` finds names and addresses only next to a cue phrase. On the sealed test split the
rules alone fully masked 35.3% of names and 68.7% of all details. Use rules alone for IDs and contact
details, not for names.

## The outgoing check

`guard` looks for structured IDs only. It does not look for names, addresses, dates of birth, or
account, policy and claim numbers. A name the detector missed is not caught by the outgoing check.

## United States identifiers

Added after the evaluation. They have unit tests, no synthetic letters and no score.

## Holds and short prompts

- Under the default `letters` profile any run of eight or more digits holds the text. Short chat
  prompts with dates or order numbers are held often.
- The `chat` profile holds fewer of them. It was not part of the sealed test run. See
  [chat-profile.md](chat-profile.md).
- On short prompts the name model over-masks: ordinary capitalised words and product names can become
  `[NAME_n]`. An allow list helps for known names.
- The share of held texts on real traffic is unknown.

## The checker

On the sealed test split the hybrid with checker (system D) held 33% of letters instead of 45%, and 65
values would have reached the LLM instead of 51. It reduces review work and lets more through. It is
off by default.

## Size and speed

Measured in December 2026 on one 8-core machine under load. Not a benchmark.

| What | Figure |
|---|---|
| Core install | about 43 MB |
| With `[ner,server]` | about 241 MB |
| Model pack | about 600 MB |
| First hybrid call (model load) | 13 to 26 s |
| One-line prompt, hybrid | about 250 ms |
| 100,000 characters, hybrid | about 173 s |
| Resident memory, hybrid | about 1.9 GB |
| Resident memory, rules | about 45 MB |

Not measured: throughput under concurrent load, GPU use, arm64, behaviour with more than one worker
process.

## Service limits

| Limit | Default |
|---|---|
| Request body | 2,000,000 bytes |
| Text masked in one request | 50,000 characters |
| Requests masked at the same time | 4; others wait up to 10 seconds, then 429 |
| Placeholder maps kept | 100,000 |
| Map lifetime | 24 hours |

A request over a limit is refused. It is never truncated. Streaming replies arrive as one event.
`/v1/embeddings`, `/v1/completions` and `/v1/responses` are not implemented.

## Platforms

- Tested on Linux x86-64. macOS and Windows are untested.
- Python 3.11 was used for the whole test suite. The unit, security, packaging and usability tests
  were also run on 3.12, 3.13 and 3.14, on one machine. See [../../PACKAGE.md](../../PACKAGE.md).
- Container: linux/amd64 only. The Kubernetes manifest is untested.
- One model pack per process.

## Not provided

No LLM, no user interface, no review screen, no single sign-on, no KMS integration, no key rotation,
no high availability, no signed packages, no certification, no penetration test. See
[security.md](security.md).

## Legal

Reversible placeholders are personal data while the map exists. A vault that holds card numbers stays
in PCI DSS scope. Using the component does not by itself make a system meet any law or standard.
