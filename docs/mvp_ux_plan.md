# Privacy Gateway MVP: user experience plan

**December 2026 · applies to the web app in `ui/` and the browser extension in `extension/`**

## What was wrong before

The proof of concept and the MVP features were built at different times, so the app showed two products
side by side:

- Two screens that did the same job: "Redact" for letters and "Analyse" for everything else.
- Two results pages: "Results" and "How well it works".
- Two review queues, and only one of them let the reviewer fix what was hidden.
- A sidebar split into "Workspace" and "Proof of concept", with eight entries.
- Technical words on screen: model names, file paths of tests, "Detector loaded".

## Principles

1. **One product, one flow.** Hide → AI helps → real details back. Every screen uses the same three steps
   and the same words.
2. **One main action per screen.** Everything else is secondary or behind "More options" or "Show details".
3. **Plain words.** "Personal details", "placeholders", "checked before sending". No layer names, model
   names or file paths on the main view.
4. **The promise is always visible.** "Only placeholders leave this computer" sits next to every send button.
5. **Nothing is a dead end.** Empty screens explain what will appear there and offer an example to try.
6. **Few colours.** Brand blue for actions, green for safe, amber for "a person should look", red only
   for blocked.

## Navigation

Six entries, in the order people use them:

| Entry | What the user does there |
|---|---|
| **Protect** (home) | Paste text or upload a file, choose what the AI should do, see the answer with the real details back |
| **Many at once** | Upload a spreadsheet of reviews or complaints and get one summary of the whole file |
| **To check** | Look at anything held back, fix what is hidden, then send or reject. A count shows when something waits |
| **Private words** | Add the organisation's own sensitive words: product names, project names, staff codes |
| **Results** | See how well it works, measured, compared with simple rules |
| **How it works** | Follow one letter through the gateway, the safety checks, and where it can run |

At the bottom of the sidebar: **Browser extension** (how to install it and use it in any AI tool) and a
single status line ("Ready · runs on this computer"; details on hover).

## Screens

### Protect

1. **Your content.** Paste text or upload a file (PDF, Word, Excel, CSV, text). "Try an example" offers
   customer letters in six languages and global reviews, emails and chats.
2. **What should the AI do?** Six choices shown as buttons, not a dropdown: How does the customer feel?,
   Answer a question, Draft a reply, Summarise, What does the customer want?, Only hide details.
3. **One button:** "Protect and send" (or "Hide details" when nothing goes to the AI). The promise sits under it.
4. **Progress:** three steps light up: Details hidden → AI answered → Real details back.
5. **Result:** a one-line verdict; the original and what the AI saw, side by side, with matching colours;
   the answer with a switch between "With real details" and "As the AI wrote it"; the checks in one folded line.
6. **More options** (folded): the finding method (recommended hybrid, rules only, model only, hybrid with a
   local double check) for comparison.

### Many at once

Upload a file, or try 40 example reviews. Choose **Quick** or **AI** with one line explaining the difference.
While it runs: a progress bar and a cancel button. After: mood split, urgent items first, top topics,
personal details hidden, and a download of the masked file with the results.

### To check

A list on the left, the held item on the right. The reason it was held is written in one sentence.
The reviewer can **select text to hide it too** or **click a hidden detail to show it**, then **Send** or
**Reject**. Every decision is logged; the log is behind "Show activity".

### Private words

One card per group of words, with a switch to turn the group on or off, and edit and delete in a small menu.
A box at the bottom to try a sentence and see what would be hidden.

### Results

Two tabs: **Customer letters** (the proof of concept: the sealed test in new wording first, then the
practice letters, messy letters, speed and answer quality) and **Any content** (the MVP: global formats,
private words, mood, long documents). Every number is compared with simple rules. The "how to read these
results" notes stay at the bottom.

### How it works

The step-by-step story of one letter, the safety checks in plain words (no file names), the four methods
compared, and where the gateway can run (web app, API, browser extension).

## Browser extension

- **Popup** with the same three steps and brand: 1 your text, 2 copy the safe version, 3 paste the AI's
  answer to get the real details back. Status shows whether the company gateway is reachable.
- **Right-click** on selected text: "Hide personal details" (opens the popup with it), and on an AI's answer:
  "Put the real details back".
- **Inside AI chat sites** (ChatGPT, Gemini, Copilot, Claude): a small "Protect" button next to the message
  box hides the personal details in what you typed, in place, before you press send.
- **Only talks to the company's own gateway.** No data goes to GenAI Protos or anyone else.
- **Settings page**: gateway address and access key; on a local demo it signs in by itself.
- The web app's "Browser extension" page offers the extension as a download with three install steps.

## How we check the experience

- Every screen is screenshotted at laptop size (1440 × 900) and read as a first-time user.
- Every visible label is checked against the plain-words rule.
- Each main task is done end to end: protect a letter, protect a PDF, run 40 reviews, release a held item
  after fixing it, add a private word, and use the extension on a chat page.
- Type checks, unit tests and the full Python test suite must pass.

## Second pass: everything in a second (6 December 2026)

Sahana's brief: the customer must get what they came for in a split second, like a popular consumer app
(Dineout, Swiggy, Zomato): things happen on their own, and detail appears only when someone asks for it.
A check of the meeting transcript also showed that Hari never asked for a "many at once" screen: his asks
were one real-world complaint with its mood, protecting a document such as a bank statement, and an admin
uploading the company's own list from a spreadsheet without code changes.

| Before | After |
|---|---|
| Dark sidebar with six entries and a status panel | Slim top bar: Protect, To check, Your words, Results; How it works and Get the extension on the right; a status dot |
| Paste, choose a task, press "Protect and send" | Paste or drop: details light up by themselves. One tap on an action card runs it |
| Six equal task buttons | Five cards, one marked "Suggested" from the content |
| Examples in a dropdown | Example chips under the box, Hari's store review first; the rest under "More examples" |
| Steps, banner, side-by-side view, checks and table all on screen | A three-stop tracker, then the answer as the main card with Copy; "How it was protected" opens the rest |
| "Many at once" screen with a Quick/Thorough choice | Drop a spreadsheet on Protect and tap "Read every row" (quick mode) |
| "Private words": groups, switches, edit icons, a form | "Your company's words": one box, type and press Enter; upload a spreadsheet; try a sentence and see it marked live; remove a word with its × |
| To check: reason banner, two text boxes, "Send to the AI" / "Reject" | One-line reason, one text, "Looks good, send it" / "Don't send"; the AI preview behind a link |
| Results: everything on one long page | The answer and four numbers; "See all the numbers" for the rest; the synthetic-data statement stays visible |
| How it works: four sections | The walkthrough, where it runs and good to know; safety checks and the four methods under "More detail" |

Kept on purpose: uncertain items still wait for a person, and nothing is sent if any check fails. The
second look by a local AI is no longer offered on Protect (the standard setting is used); it remains in
the POC results.

Checked by clicking through every screen in Edge: the store review hidden on arrival (6 details), mood and
reply (the reply now addresses the writer, not the staff member they mention), typed text hidden as it is
written, the 40-review spreadsheet read row by row, the bank statement summarised, a held item released,
a company word added, found in a sentence and removed, the results expanded, and old links still landing
on the right screen.

Later the same day:

- **The page starts empty.** The box waits for the person's own text, and the examples sit under it.
- **Follow-up questions.** People can keep asking about the same text, like a chat. The gateway remembers
  the protected text and the last three turns for 24 hours, in memory and with placeholders only. Each new
  question is hidden with the same numbering, so [NAME_1] stays the same person.
- **Any chat site in the extension.** On a site that is not built in (for example chatbotapp.ai), the popup
  shows **Protect this site**. The browser asks once, for that site only. The extension then registers the
  same in-page script there and hides what is already typed. Sites that name no send button are handled
  too: an icon-only or submit button next to the message box counts as Send, and Enter is pressed again
  rather than guessing a button.

Third pass (6 December 2026, evening), after Sahana asked for a cleaner page and a different way to move
around:

| Before | After |
|---|---|
| Top bar with every section | No header bar and no sidebar: the logo floats at the top left, and a glass dock floats at the bottom centre (icon above label, the current place in blue, a count on To check, a status dot). It works like the dock on a phone and leaves the whole page to the content |
| Example chips and "More examples" under the box | One "Try an example" list inside the box, next to Copy safe text and Clear; it holds every example and the spreadsheet |
| Action cards with hints, plus a promise line | One row of filter-style chips after "Ask the AI to"; the suggested one has a soft tint |
| To check: the same sentence twice | The empty state just says "All clear for now." |

**One numbering per chat in the extension.** Before, every message in a chat was masked on its own, so
[NAME_1] could be Priya in the first message and Arjun in the second, and putting an answer back could
pick the wrong person. Now the extension keeps one conversation per tab and site: the first message
starts it (`conversation: "new"` on `/v2/analyse`), later messages continue it, and the gateway reuses
the same numbering and the same vault entry for 24 hours. A closed tab forgets its conversation. Checked
in Edge across three messages: Priya stayed [NAME_1], Arjun became [NAME_2] and stayed [NAME_2], and one
answer using all four placeholders came back with all four real details.
