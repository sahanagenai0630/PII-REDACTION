# Findings summary: a privacy filter for cloud AI

**For the content team · GenAI Protos internal proof of concept · December 2026 · made-up data only**

**[Final test run: pending]** These findings come from our practice letters. Once the sealed set of
letters has been scored, the headline will be updated with that result.

## In short

Banks want to use cloud AI on customer letters, but those letters are full of personal details. We built
a filter that runs inside the bank's network. It hides every personal detail behind a placeholder before
the AI sees the letter, then puts the details back into the AI's reply.

On 396 made-up letters in six languages, **not a single personal detail would have reached the AI.**
Simple rules alone let 19 names through. It all ran on an ordinary laptop.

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

- **Nothing personal got out** with the combined filter. Rules alone leaked 19 names, and the AI model alone
  leaked 30 details.
- **It copes with messy letters.** When ID numbers were broken across a line, rules caught 8% of them; the
  combined filter caught 91%.
- **It's better than rules at finding names**, and the margin isn't down to chance.
- **The AI still does its job.** It understood what the customer wanted in 9 out of 10 masked letters,
  and never saw a real detail.
- **It runs on a normal laptop**, in about a second per letter, with no internet.

## What it doesn't do (yet)

- **It has only been tested on made-up data**, so we can't say how it would do on real letters.
- **Placeholders still count as personal data under the GDPR**, because they can be reversed. Encrypting
  them is good practice, not proof of compliance.
- **Indirect clues aren't covered.** A rare job title plus a small town can still identify someone.
- **New ID formats or letter types need re-testing.**
- **Hindi script is its weak spot:** about 1 in 10 Hindi letters still had a detail partly showing.
- **About 4 in 10 letters wait for a person** to double-check, which takes reviewer time.

## Questions people ask

**Does the AI ever see real data?** No. Every outgoing message is checked, and in our test nothing
personal would have been sent.

**Why not just use rules?** They're great with neat ID numbers but miss names and fall apart on messy text.

**Why not just use an AI model?** On its own it misses long ID numbers, and a third of letters would have
leaked something.

**Can the real details be recovered?** Yes, but only by staff with permission, and every time it happens
it's logged.
