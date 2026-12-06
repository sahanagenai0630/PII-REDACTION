# Privacy Gateway browser extension

Use any AI tool in the browser without sending it personal details. Works in Chrome and Edge.

- **Inside AI chat sites** (ChatGPT, Gemini, Copilot, Claude): just press **Send** (or Enter). The extension
  holds the message back, hides the personal details in place, then sends it. If the gateway cannot be reached
  the message is not sent. The small **Protect** button above the message box does the same without sending.
  The switch **Protect when I press Send** (popup and Settings) turns this off.
- **Any other chat site**: open the extension on that site and press **Protect this site**. The browser asks
  once, for that site only; from then on the same protection runs there (and what is already typed is hidden
  at once). **Stop** removes it again.
- **Files**: the popup's **File** tab takes a PDF, Word, Excel, CSV or text file and gives a safe copy
  (Word download or copy as text) to attach to any AI tool.
- **Whole page**: **Take the text from this page** in the popup, or right-click → **Hide personal details on
  this page**. Reads your selection if there is one, else the main part of the page (an open email, an
  article). A page is only read when you ask.
- **On any page**: select text, right-click, **Hide personal details**. Select an AI's answer, right-click,
  **Put the real details back**.
- **Toolbar popup**: paste text to hide details, or paste an answer to put them back.

The extension talks only to your company's own Privacy Gateway (the address in Settings). Nothing is sent
to GenAI Protos or anyone else. Synthetic data only while this is a prototype.

## Install

1. Start the gateway: `python scripts/demo.py` (http://localhost:8000). The web app's **Browser extension**
   page also offers this folder as a zip.
2. Chrome or Edge → Extensions → turn on **Developer mode** → **Load unpacked** → choose this `extension/` folder.
3. Open an AI chat site, type a message with personal details and press **Send**.

## How it works

| File | Job |
|---|---|
| `shared.js` | The only code that talks to the gateway: hide text (`/v2/analyse`, nothing sent to any AI), hide a file or a long page (`/v2/documents`, read in memory, never stored), safe copy download, and put back (`/restore`, needs the restore role) |
| `background.js` | Right-click menus, and the work behind the in-page button (pages never call the gateway themselves) |
| `content.js` | Protect on Send (Enter or the site's send button), the Protect button and result panels on AI chat sites, in a closed shadow root so the page cannot style or read them |
| `popup.*`, `options.*` | The toolbar popup and the settings page |

Every message in one tab on one site shares one numbering (a conversation kept by the gateway for 24 hours),
so [NAME_1] means the same person in the first message and the tenth, and one answer goes back in one go.
Closing the tab ends the conversation.

Putting details back uses the request ids of the texts protected in this browser session (kept in session
storage, cleared when the browser closes), newest first. On a local demo gateway with no key set, the
extension signs in with the demo key the gateway gives to localhost only; anywhere else it needs an access key
with the restore role (Settings). Every restore is logged by the gateway.

## Next steps

- Company roll-out through browser policy, with the gateway address and key set by IT.
- A gateway address over HTTPS with the company's certificate.
- More AI sites, and file attachments inside the chat sites themselves (today a file goes through the popup).
- Sites change their send buttons: re-test protect-on-Send when a supported site updates its page.
