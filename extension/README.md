# Privacy Gateway browser extension

Use any AI tool in the browser without sending it personal details. Works in Chrome and Edge.

- **Inside AI chat sites** (ChatGPT, Gemini, Copilot, Claude): a small **Protect** button appears above the
  message box. It hides the personal details in what you typed, in place, before you press send.
- **On any page**: select text, right-click, **Hide personal details**. Select an AI's answer, right-click,
  **Put the real details back**.
- **Toolbar popup**: paste text to hide details, or paste an answer to put them back.

The extension talks only to your company's own Privacy Gateway (the address in Settings). Nothing is sent
to GenAI Protos or anyone else. Synthetic data only while this is a prototype.

## Install

1. Start the gateway: `python scripts/demo.py` (http://localhost:8000). The web app's **Browser extension**
   page also offers this folder as a zip.
2. Chrome or Edge → Extensions → turn on **Developer mode** → **Load unpacked** → choose this `extension/` folder.
3. Open an AI chat site, type a message with personal details and press **Protect**.

## How it works

| File | Job |
|---|---|
| `shared.js` | The only code that talks to the gateway: hide (`/v2/analyse`, nothing sent to any AI) and put back (`/restore`, needs the restore role) |
| `background.js` | Right-click menus, and the work behind the in-page button (pages never call the gateway themselves) |
| `content.js` | The Protect button and result panels on AI chat sites, in a closed shadow root so the page cannot style or read them |
| `popup.*`, `options.*` | The toolbar popup and the settings page |

Putting details back uses the request ids of the texts protected in this browser session (kept in session
storage, cleared when the browser closes), newest first. On a local demo gateway with no key set, the
extension signs in with the demo key the gateway gives to localhost only; anywhere else it needs an access key
with the restore role (Settings). Every restore is logged by the gateway.

## Next steps

- Company roll-out through browser policy, with the gateway address and key set by IT.
- A gateway address over HTTPS with the company's certificate.
- More AI sites, and a check before the send button that warns if nothing was protected.
