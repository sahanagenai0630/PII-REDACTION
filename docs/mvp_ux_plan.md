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
