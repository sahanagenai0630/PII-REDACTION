# Findings summary: Privacy Gateway

**For content development · GenAI Protos proof of concept · December 2026 · synthetic data only**

## In one paragraph

Banks want to use cloud AI on customer letters, but those letters are full of personal details. We built
**Privacy Gateway**, a filter that runs inside the bank's own network. It hides every personal detail it
finds behind a placeholder such as `[NAME_1]` before the AI sees the letter, then puts the real details
back into the AI's reply for staff who are allowed to see them. On a sealed set of 392 letters in six
languages, written in wording it had never seen, **it hid 93.1% of personal details against 68.7% for
simple rules, and cut the personal values that would reach the AI by 88%.** It runs on an ordinary laptop
with no internet connection.

## The problem

- Privacy laws in India (the DPDP Act, core duties from May 2027) and Europe (the GDPR) make it risky to
  send customer details to an outside AI service.
- Cloud redaction tools have to receive the data in order to hide it.
- Simple pattern-matching rules miss names and break as soon as a number has a stray space or a scanning
  error.

## What we built

- **A filter that runs entirely inside the network.** The AI only ever receives placeholders.
- **A hybrid detector:** rules that check ID numbers digit by digit, plus a compact AI model that finds
  names, addresses and dates of birth.
- **Safety nets:** uncertain letters wait for a person, every outgoing message gets a final check, real
  values are encrypted and erased after 24 hours, and every restore is logged.
- **A complete product:** a branded web app (Redact, Review, Results, How it works), a one-command Docker
  deployment and a 90-second product film.
- **A fair test:** four approaches compared on the same letters, with a sealed set in new wording scored
  once, at the end.

## What we found

- **93.1% of personal details hidden in unseen letters**, against 68.7% for rules, at 96% precision.
- **88% fewer personal values would reach the AI** than with rules (51 against 413), and **none at all**
  on the practice letters.
- **2.5 times as many names caught** as rules (about 90% against 35%).
- **More than 98% of details hidden in German, French and Spanish letters**, and 97.7% in English.
- **It copes with messy letters:** 91% of ID numbers broken across a line were still caught; rules caught 8%.
- **The AI still does its job:** it understood the customer's request in 9 out of 10 masked letters, and
  never saw a real detail.
- **It met every agreed precision limit**, met three of the five catch targets on unseen wording, and came
  within 0.2 and 1.3 points of the other two.
- **It runs on a normal laptop**, in one to two seconds a letter.

## Where it goes next

- **Hindi in Devanagari script** is the largest opportunity: the detection model was not trained on Hindi,
  and adding a Hindi-capable model is the planned step.
- **More phrasings of partial numbers** ("the card that ends with…") and numbers written out in words.
- **A pilot on a client's own letters**, inside their network, re-measured with the included tools.

## Important to know

- **Placeholders are still personal data under the GDPR**, because they can be reversed. The encrypted vault
  is a design choice, not a compliance claim.
- **Indirect identifiers are out of scope**: a rare job title plus a small town can still identify someone.
- **All data is synthetic.** The results are not evidence of performance on real customer traffic.
- **New ID formats or letter types need re-testing** before relying on these numbers.

## Questions people ask

**Does the AI ever see real data?** The design sends only placeholders, and a final check blocks any
recognisable ID number before a message leaves. On unseen wording the filter reduced the values that would
reach the AI by 88% compared with rules, and uncertain letters wait for a person.

**Why not just use rules?** Rules are excellent with neatly typed ID numbers but cannot recognise names and
break on messy text. The hybrid keeps the rules' strength and adds the model's.

**Why not just use an AI model?** On its own it is less dependable on long ID numbers, and to stay safe it
holds almost two thirds of letters for a person.

**Can the real details be recovered?** Yes, only by staff with permission, and every recovery is logged.
