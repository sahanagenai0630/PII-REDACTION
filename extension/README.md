# Browser extension (prototype)

Hide personal details in any text **before** pasting it into an AI tool (ChatGPT, Gemini, Copilot…), then
paste the AI's answer back to put the real details in again. Text goes only to your company's own Privacy
Gateway; nothing is sent to GenAI Protos or anyone else. Synthetic data only while this is a prototype.

1. Start the gateway: `python scripts/demo.py` (http://localhost:8000).
2. Chrome or Edge → Extensions → turn on Developer mode → **Load unpacked** → choose this `extension/` folder.
3. Select text on any page → right-click → **Hide personal details**, or open the toolbar icon and paste.
4. Copy the masked text into the AI tool. Paste its answer into step 3 and press **Put details back**.

Putting details back needs an access key with the restore role (Settings in the popup); every restore is
logged by the gateway. The gateway address and key are kept in the browser's local extension storage.

Not done yet: a version that masks automatically inside the AI tool's own text box, managed deployment
through company browser policy, and a gateway address over HTTPS with a real certificate.
