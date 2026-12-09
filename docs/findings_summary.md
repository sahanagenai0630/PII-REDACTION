# Findings summary: a privacy filter for cloud AI

**For the content team · GenAI Protos internal proof of concept · December 2026 · made-up data only**

We tested on two sets of made-up letters: practice letters, and a sealed set written in new wording that
was scored once, at the end. The sealed result is the fair one, so it comes first.

## In short

Banks want to use cloud AI on customer letters, but those letters are full of personal details. We built
a filter that runs inside the bank's network. It swaps the personal details it finds for placeholders before
the AI sees the letter, then puts the details back into the AI's reply. It does not find all of them: the
measured share is below.

On 392 sealed letters in six languages, **the filter hid 93% of personal details, against 69% for simple
rules.** Rules would have let over 400 details through to the AI; the filter let 51 through, in about 1 in
10 letters. That's a big step up from rules, but **not yet leak-proof.** It all ran on an ordinary laptop.

## The problem

- Privacy laws in India (the DPDP Act, from May 2027) and Europe (GDPR) make it risky to send customer
  details to an outside AI service.
- Cloud redaction tools have to see the data in order to hide it.
- Simple pattern-matching rules miss names, and break as soon as a number is typed with a space or a
  scanning error.

## What we did

- **Built the filter to run entirely inside the network.** Only placeholders like `[NAME_1]` ever leave.
- **Combined two methods:** rules that check ID numbers digit by digit, and a small AI model that spots
  names and addresses.
- **Added safety nets:** unsure letters wait for a person, and every outgoing message gets one last
  check, which blocks it if an ID number is still visible.
- **Tested it fairly:** four approaches compared on the same 2,000 made-up letters, with a separate set in
  new wording kept aside for one final test.

## What we found

- **Far better than rules on new wording.** The filter hid 93% of personal details; rules hid 69%. It
  found 91% of names, where rules found 35%.
- **Not leak-proof yet.** About 1 in 10 letters would still have reached the AI with a detail showing,
  mostly Hindi names and partial account or card numbers written in ways the rules didn't know ("the card
  that ends with").
- **It never over-masks beyond the agreed limits**, and it met three of the five accuracy targets set in
  advance, missing the other two (check-digit IDs and names) by small margins.
- **It copes with messy letters.** When ID numbers were broken across a line, rules caught 8% of them; the
  filter caught 91%.
- **The AI still does its job.** It understood what the customer wanted in 9 out of 10 masked letters,
  and never saw a real detail.
- **It runs on a normal laptop**, in about a second per letter, with no internet.

## What it doesn't do (yet)

- **It has only been tested on made-up data**, so we can't say how it would do on real letters.
- **Placeholders still count as personal data under the GDPR**, because they can be reversed. Encrypting
  them is good practice, not proof of compliance.
- **Indirect clues aren't covered.** A rare job title plus a small town can still identify someone.
- **New ID formats or letter types need re-testing.**
- **Hindi script is its weak spot:** most Hindi letters in new wording still had a detail showing.
- **About 4 in 10 letters wait for a person** to double-check, which takes reviewer time.

## Questions people ask

**Does the AI ever see real data?** Sometimes, yes. Every outgoing message is checked for ID numbers, and
unsure letters wait for a person, but on letters in new wording about 1 in 10 still went out with a
detail showing, usually a name or the last digits of an account. That's the main thing to fix next.

**Why not just use rules?** They're great with neat ID numbers but miss names and fall apart on messy text.

**Why not just use an AI model?** On its own it misses long ID numbers, and to stay safe it holds almost
two thirds of letters for a person to check.

**Can the real details be recovered?** Yes, but only by staff with permission, and every time it happens
it's logged.
