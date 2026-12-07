# Privacy Gateway MVP: functional and technical document

GenAI Protos · R&D · 6 December 2026 · Status: built and tested on the `mvp` branch; the scope decision
(D14 in TRACKER.md) is with Prajakta and Siddhant

All data in this document is synthetic. Results are not evidence of performance on real customer traffic.

Screenshots: `docs/mvp/screens/`. Case study: [mvp_case_study.md](mvp_case_study.md). Blog:
[mvp_blog.md](mvp_blog.md). Product film: `docs/demo/privacy_gateway_product.mp4`.

---

## Part 1. Functional

### 1.1 From proof of concept to product

The proof of concept answered one question: can a small detector running inside the company catch personal
data well enough to sit in front of an outside AI, and does it beat plain rules? It did. On 392 sealed
synthetic letters in six languages, in wording it had never seen, it hid 93.1% of personal details against
68.7% for rules, and cut the personal values that would reach the AI from 413 to 51 (88% fewer).

At the R&D demo on 4 December, Hari asked for a product that a client would trust with any content, not
only letters. The MVP turns the POC into that product, in three steps:

| | Proof of concept (1 Dec) | First MVP (4 Dec) | MVP today (6 Dec) |
|---|---|---|---|
| What goes in | Customer letters | Any text, PDF, Word, Excel, CSV | The same, from the web app or from any AI chat site through the browser extension |
| How it looks | Four screens: Redact, Review, Results, How it works | Two sidebar groups (Workspace and Proof of concept), one big "Protect and send" button | One product. No header bar or sidebar: a floating dock at the bottom; details hidden the moment text is pasted; one tap on what the AI should do |
| What the AI does | Summarise, classify, draft a reply | Plus mood, questions, batches of rows | Plus follow-up questions like a chat, with the same placeholders |
| Company terms | None | A "Private terms" form with groups and switches | "Your company's words": one box, type and press Enter, or upload a spreadsheet |
| Checks | Final check before sending, review queue, audit | A trust report on every request | The same checks, with the answer first and the proof one tap away |
| Browser | None | A right-click prototype | Protect on Send in ChatGPT, Gemini, Copilot and Claude, and any other chat site after one tap; files and whole pages; one numbering per chat |

Hari's points map to the MVP like this:

| Hari's point | What the MVP does |
|---|---|
| Any content, not only letters | Paste any text (review, complaint, email, chat, internal note) or drop a file |
| Long documents, PDF, Word, Excel | Files are read page by page (PDF, Word, Excel, CSV, text), masked with one numbering across all pages, and downloadable as a masked Word file. Questions on long files use the pages closest to the question |
| Sentiment analysis | Mood, urgency, signals (wants a refund, may leave, legal threat, fraud concern, staff complaint, repeat issue, praise) and topics, each backed by a quote from the text. A spreadsheet of reviews is read row by row |
| Company-specific terms, no code changes | "Your company's words": product names, project names and staff codes, always hidden as [TERM_n]. Add one word, or upload a spreadsheet; similar words are found by the AI model without retraining |
| A framework you can trust: full scan, checklist, grounded rules, hallucination control, guardrails, confidence | A trust report on every request: what was scanned, what found it, how sure it was, what was sent, and every check on the answer, in plain words |
| Evals | A repeatable evaluation (section 2.7), with the rules-only method as the simpler comparison, as in the POC |
| Global, not India-only | US and UK formats (Social Security, routing, National Insurance, sort code, phones, addresses, postcodes); examples from the US, UK, Europe and India |
| App and AI deployed separately; a Chrome extension | The AI runs as its own service (Ollama locally, or Gemini with synthetic data only). The extension talks only to the company's own gateway |

### 1.2 Who uses it

- **Customer-experience teams** reading reviews and complaints: paste one, or drop a spreadsheet, and get the
  mood, the signals and a reply draft without the customer's details leaving the company.
- **Case workers** (claims, disputes, address changes) who want a summary, a reply or an answer about a long
  case file or a bank statement.
- **Any employee using an AI chat site** at work: with the extension they type as usual and press Send; the
  AI only ever receives placeholders.
- **Compliance or data-protection staff**: they keep the company's word list, look at anything held for a
  check, and read the audit of who saw real values.

### 1.3 Moving around

The page belongs to the content. The logo sits quietly at the top left, and a floating dock at the bottom
centre holds the six places, icon above label, like the dock on a phone:

**Protect** · **To check** (with a count when something is waiting) · **Your words** · **Results** | **How it
works** · **Extension**, and a small dot that shows the gateway is running.

Old links such as `#/many` and `#/batch` still land on Protect.

### 1.4 The screens

1. **Protect.** One box, which starts empty. Paste text or drop a file; the personal details light up by
   themselves and a line says how many were hidden, with the main kinds next to it (for example "6
   personal details hidden", then "2 names · 1 address · 1 card · 1 phone"). Every example (a US store review, a UK bank complaint, an insurance claim, a bank statement, a
   message trying to trick the AI, letters in English, Hinglish, Hindi, German, French and Spanish, and a
   spreadsheet of 40 reviews) is in one **Try an example** list inside the box, next to **Copy safe text**
   and **Clear**.

   Under the box, a row of filter-style chips after **Ask the AI to**: Draft a reply, Summarise, How do they
   feel?, What do they want?, Ask a question. The likely one is tinted. One tap runs it. A three-stop tracker
   follows the work (hidden, asked, checked), then the answer comes back with the real details in place and
   a Copy button. **Show it as the AI wrote it** shows the placeholders; **How it was protected** opens what
   the AI saw, the checklist and the list of hidden details with how sure each one was.

   Under the answer, people can **keep asking** ("make it shorter", "who is Tyler in this story?"). Each
   question is hidden with the same placeholders, the AI sees the earlier turns with placeholders only, and
   every answer comes back with the real details.

   A spreadsheet adds **Read every row**: each row is hidden and read, with the mood split, the urgent rows
   first and a masked download.
2. **To check.** Anything the checks were unsure about waits here, with its reason in one line. Coloured
   words will be hidden; select a missed word to hide it too, or click a coloured one to show it. Then
   **Looks good, send it** or **Don't send**. A final check still runs. When nothing is waiting, the page
   simply says "All clear for now."
3. **Your words.** One box: type a word and press Enter, or upload a spreadsheet (one word per row). Try a
   sentence and see your words marked as you type. Each word can be removed with its ×.
4. **Results.** The answer to the POC question and four key numbers first; **See all the numbers** opens
   the comparison, the practice letters, speed, messier letters and the breakdown. A second tab, **Any
   content**, covers worldwide formats, company words, mood and long documents.
5. **How it works.** One made-up letter, step by step, where the product can run, and what is good to know.
   The safety checks and the four approaches are under **More detail**.
6. **Extension.** What the extension does, a download, and three install steps.

![Figure 1 — Protect: details light up the moment text is pasted](mvp/screens/02_details_hidden_on_paste.png)

![Figure 2 — The answer, with the real details back in place](mvp/screens/04_answer_real_details.png)

![Figure 3 — Follow-up questions keep the same placeholders](mvp/screens/05_follow_up.png)

![Figure 4 — How it was protected: what the AI saw](mvp/screens/06_what_the_ai_saw.png)

![Figure 5 — A spreadsheet of reviews, read row by row](mvp/screens/08_spreadsheet_rows.png)

![Figure 6 — To check: anything unsure waits for a person](mvp/screens/11_to_check.png)

![Figure 7 — Your company's words](mvp/screens/12_your_words.png)

![Figure 8 — Results: the answer first, all the numbers one tap away](mvp/screens/13_results.png)

### 1.5 The browser extension

**Why it matters.** Many people already use AI chat sites at work, and they paste in whatever they are working
on: a customer's complaint, an email thread, a claim. The web app protects people who come to it. The
extension protects people where they already are. They keep using ChatGPT, Gemini, Copilot or Claude exactly
as before, and when they press Send, the company's own gateway swaps the personal details for placeholders
before the message leaves the browser. There is nothing new to learn, and no change to how anyone works.

It runs in Chrome and Edge and talks only to the company's own gateway. Nothing goes to GenAI Protos or
anyone else.

**What it does**

| Feature | What happens |
|---|---|
| Protect on Send | In ChatGPT, Gemini, Copilot and Claude, the message is masked when Send is pressed (the button or Enter), and only then sent. If the gateway cannot be reached, nothing is sent and the message stays in the box |
| Any other chat site | One tap on **Protect this site**. The browser asks once, for that site only, and from then on Send is protected there too. Send buttons that are only an arrow icon are recognised |
| One numbering per chat | Every message in one tab on one site shares one numbering, so [NAME_1] is the same person in the first message and the tenth |
| Files and pages | The popup takes a PDF, Word, Excel, CSV or text file and gives back a safe Word copy to attach, or takes the text of the page being read, such as an open email |
| Real details back | Select the AI's answer and right-click **Put the real details back**, or paste it into the **Put back** tab. Only staff with permission get the real details, and every restore is logged |

**Install (about a minute).** Open **Extension** in the web app and press **Download the extension**. Unzip it,
open the browser's Extensions page, turn on Developer mode, choose **Load unpacked** and pick the unzipped
folder. For a company roll-out, IT can install it for everyone through browser policy instead (section
2.10).

![Figure 9 — The Extension page in the web app: what it does, the download and three install steps](mvp/screens/16_extension_page.png)

#### Demo, step by step

The demo below was run in Edge on a test chat page that behaves like an AI chat site (a message box and an
arrow-only Send button, with no AI behind it), so that every step could be repeated and checked. All names
and numbers are synthetic.

**Step 1. Protect the site.** The test page is not one of the four built-in sites, so the popup offers
**Protect this site**. One tap, and the popup confirms: "Protected: details are hidden when you press Send".

![Figure 10 — Before: the site is not protected yet, and one tap protects it](mvp/screens/17_ext_popup_protect_site.png "7")

![Figure 11 — After: Send is protected on this site](mvp/screens/18_ext_popup_protected.png "7")

**Step 2. Type as usual.** Here the person has already sent "Hi, I am Priya Nair and my phone is +91 98470
33121", which went out as placeholders. Now they type a second message with real details in it: "My colleague
Arjun Mehta will call from +91 98201 44551."

![Figure 12 — The real details are still in the box. Nothing has been sent yet](mvp/screens/18b_ext_chat_before_send.png)

**Step 3. Press Send.** The extension holds the message back, has it masked by the gateway, and then sends
it. The chat site only receives placeholders. A third message, "Please draft a note to Priya Nair, copying
Arjun Mehta", is sent the same way. Priya stays [NAME_1] and Arjun stays [NAME_2] in every message, because
the whole chat shares one numbering.

![Figure 13 — What the chat site received: placeholders only, the same numbering across three messages](mvp/screens/19_ext_chat_placeholders_only.png)

**Step 4. Get the real details back.** The AI answers with placeholders. The person selects the answer and
right-clicks **Put the real details back**, or pastes it into the **Put back** tab. In the demo we pasted an
example answer, "Dear [NAME_1], [NAME_2] will call you on [PHONE_2] today. We also have [PHONE_1] on file.",
and it came back as "Dear Priya Nair, Arjun Mehta will call you on +91 98201 44551 today. We also have +91
98470 33121 on file." All four details went back to the right person, from one answer that spans three
messages.

![Figure 14 — Put back: one answer, all four real details back in the right places](mvp/screens/20_ext_put_back.png "7")

**Step 5. Files too.** In the **File** tab the person drops a file (here, a synthetic change-of-address
letter). Six personal details are hidden, and the safe copy can be downloaded as Word or copied as text, to
attach to any AI tool.

![Figure 15 — A file made safe in the popup: 6 personal details hidden](mvp/screens/21_ext_file.png "7")

**Step 6. Settings.** The settings page shows the one address the extension talks to, the access key (needed
only for putting real details back) and the **Protect when I press Send** switch.

![Figure 16 — Settings: one gateway address, and nothing sent anywhere else](mvp/screens/22_ext_settings.png "12")

**What the demo showed:** in all three messages the chat site received placeholders only. Typed text, a click
on the arrow button and the Enter key were all protected. One answer brought back all four real details, each
in the right place.

### 1.6 What happens to one request

1. **Input check.** Size limit; wording that tries to instruct the AI ("ignore all previous instructions")
   is flagged. It is fenced as data and never followed.
2. **Full scan of every character.** ID number checks with check digits (India, EU, US, UK, plus partial
   numbers such as "card ending 4521"), the name and address finder, the company's words, and for unsure
   details an optional second look by the local AI.
3. **Mask.** Each value becomes a placeholder such as [NAME_1]; the same value keeps the same placeholder
   across a request, a whole document, a follow-up conversation or an extension chat. Where two detections
   overlap, both are hidden. The placeholder map is stored encrypted for 24 hours.
4. **Hold.** If a detail is unsure, or something risky is still visible (an ID-shaped number, an email, a
   title followed by a name), the request waits in To check. Nothing is sent.
5. **Final check.** The exact outgoing text is scanned again for any ID number or company word. Any hit
   blocks the request.
6. **The AI.** Receives placeholders only. Mood answers must use a fixed format.
7. **Answer checks.** Wrong format: one retry, then "unknown" (never a guess). Every mood judgement must
   quote words that are really in the text, or it is dropped (hallucination control). A keyword method gives
   a second opinion; a clash is flagged. Placeholders the AI invented are flagged and never filled in. ID
   numbers, phones or emails the AI made up are replaced with [REMOVED].
8. **Restore.** Real details are put back only for the restore role, and every restore is logged.
9. **Trust report.** Every step above is one line of the checklist behind "How it was protected".

---

## Part 2. Technical

### 2.1 Architecture

Diagram: `docs/architecture/mvp_arch.svg` (editable source) and `mvp_arch.png`.

![Figure 17 — Privacy Gateway architecture: what stays inside the company, and the only line placeholders cross](architecture/mvp_arch.png)

The MVP is a layer next to the POC, not a rewrite. The sealed POC (systems A to D, scoring, pass marks,
test results) is unchanged; the MVP reuses its normaliser, rules, NER model, merger, tokeniser, vault,
hold logic, egress guard and LLM clients.

| Part | Where | What it does |
|---|---|---|
| Packaged engine | `privacy_gateway/` (`PACKAGE.md`) | The detection engine as one installable component: rules, NER model, placeholders, vault, outgoing check and LLM client, with a small Python interface (`Gateway.redact`, `guard`, `restore`, `chat`, and `Conversation` for one numbering across several texts). The MVP and the POC gateway both run on it |
| US identifiers in the engine | `privacy_gateway/idformats/us.py` | SSN, ITIN, EIN, ABA routing, US passport and US phone. The MVP shows SSN, routing and phone under its own names, so a value has one name whichever rule found it; ITIN, EIN and US passport are new coverage |
| Global ID formats | `privacy_gateway/idformats/global_ids.py` | Validators and generators for US SSN, ABA routing (checksum), UK National Insurance, sort code, US and UK phones (fiction ranges for generation) |
| Detection | `mvp/detect.py` | POC detection (system C or D) plus global rules, more partial-number phrasings, sign-off names, private terms (exact, pattern, and model-matched by description); union on overlap; offsets mapped back to the original text |
| Private terms | `mvp/terms.py`, `configs/custom_terms.yaml` | Thread-safe store; the seed list is in git, the client's working copy is in `data/runtime/` (git-ignored); regular expressions are checked for nested quantifiers (no hangs) |
| Sentiment | `mvp/sentiment.py` | Answer format (Pydantic model and JSON schema given to the model), parsing, grounding check, keyword baseline |
| Guardrails | `mvp/guardrails.py` | Input checks, final outgoing check (POC egress guard + global IDs + private terms), answer checks |
| Trust report | `mvp/trust.py` | Checklist with pass / look at / stopped / skipped; counts and kinds only |
| Service | `mvp/service.py` | One request end to end; held queue; document sessions; follow-up conversations (the masked text and the last three turns, 24 h in memory); extension conversations (one numbering per chat, 24 h); 18,000-character AI window with page selection by question |
| Documents | `mvp/documents.py` | PDF (text layer), Word (paragraphs and tables), Excel, CSV, text; masked copy as Word |
| Batch | `mvp/batch.py` | Background jobs, summary, masked CSV export |
| API | `api/mvp_router.py` | `/v2/*` endpoints next to the POC endpoints |
| UI | `ui/src/App.tsx` (floating dock), `ui/src/pages/Protect.tsx`, `Check.tsx`, `Terms.tsx`, `Results.tsx`, `About.tsx`, `Extension.tsx` | The six places in section 1.4 |
| Browser extension | `extension/` (Manifest V3) | Protect on Send, Protect this site, files and pages, put back; calls only the gateway (section 2.5) |
| Evaluation | `eval/mvp_eval.py`, `datagen/mvp_reviews.py`, `datagen/mvp_docs.py` | Section 2.6 |

### 2.2 API (`/v2`)

| Endpoint | Role | Purpose |
|---|---|---|
| `GET /v2/info`, `GET /v2/samples`, `GET /v2/samples/reviews.csv` | any | Tasks, limits, which AI is live; synthetic samples |
| `POST /v2/analyse` | any | `{text, task, question?, system?, fast?, conversation?}`: masking, answer, sentiment, trust report. `conversation` (masking only): `"new"` starts a chat, an earlier `request_id` continues its numbering |
| `POST /v2/followup/{request_id}` | any | `{question}`: a follow-up on an answered text or document, with the same placeholders and the last three turns; 404 when unknown or expired |
| `GET /v2/held`, `POST /v2/held/{id}` | restore | Held requests; release or reject |
| `POST /v2/documents`, `POST /v2/documents/{id}/ask`, `GET /v2/documents/{id}/download` | any | Upload and mask a file; ask about it; download the masked copy |
| `POST /v2/batch`, `POST /v2/batch/texts`, `GET /v2/batch/{id}`, `.../cancel`, `.../export` | any | Batch jobs; restored summaries only for the restore role |
| `GET/PUT /v2/terms`, `POST /v2/terms/category`, `DELETE /v2/terms/{name}`, `POST /v2/terms/upload`, `POST /v2/terms/test` | restore to change | Private terms |
| `GET /v2/audit` | restore | Who restored what, when, with counts (never values) |
| `GET /v2/evals` | any | The evaluation results |
| `GET /v2/extension.zip` | any | The browser extension, ready to load |

Errors keep the POC's single shape and never echo the input. Files are read in memory and never stored.

### 2.3 Contract change (proposed)

Six entity types are added in a new class, `EXTENDED`: `SSN`, `ROUTING_NO`, `UK_NINO`, `SORT_CODE`,
`PHONE_INTL`, `CUSTOM` (placeholders `[SSN_n]`, `[ROUTING_n]`, `[NINO_n]`, `[SORTCODE_n]`, `[PHONE_n]`,
`[TERM_n]`). They are masked, but they are not in the POC's must-mask set, scoring or pass marks, and the
local AI check of system D still sees only the POC types (`contracts.entities.POC_TYPES`). Two contract
tests now check the POC types only, and a new test pins the extended set. This needs the leads'
agreement (CLAUDE.md hard rule 10).

### 2.4 Models

No new model. The MVP uses the POC's two models:

- **Name and address finder:** `urchade/gliner_multi_pii-v1` (GLiNER, Apache 2.0), CPU, offline at run time.
  The MVP also passes each private-term description to it as an extra label, so it finds similar words
  without retraining.
- **Model packs without PyTorch:** the same name model can also run on ONNX Runtime from a model pack
  (`model.onnx`, `tokenizer.json` and a manifest with a SHA-256 for every file). On the dev split the full
  and half-size packs found exactly the same spans as PyTorch on all 396 letters, and system C kept the
  same results. Ordinary 8-bit compression lost most detections, so it is not offered. The engine uses a
  pack when one is installed, and PyTorch otherwise, so the evaluated set-up is unchanged.
- **Local AI:** Qwen3.5 through Ollama (2B installed on the demo laptop; 4B is the default when installed),
  thinking off, JSON schema enforced while generating for sentiment. Gemini is allowed only with
  `SYNTHETIC_ONLY=true`.

### 2.5 Browser extension

Manifest V3, version 0.5.0, for Chrome and Edge. `shared.js` is the only code that talks to the gateway;
`content.js` runs in the chat page inside a closed shadow root, so the page cannot read or restyle it;
`background.js` holds the right-click menus and the work behind the in-page button, so the page itself never
calls the gateway.

- **Protect on Send.** Listeners on `window` in the capture phase catch Enter and clicks on the send button
  (a labelled send or submit button, or a submit or icon-only button inside the message box). The text is
  masked first; only then is the original click or Enter replayed. If masking fails, nothing is sent.
- **Protect this site.** `optional_host_permissions` lets the popup ask for one site at a time; the content
  script is then registered for that site with `chrome.scripting.registerContentScripts`.
- **One numbering per chat.** The extension keeps one conversation id per tab and site in session storage and
  sends it as `conversation` on `/v2/analyse`; the gateway reuses the same numbering and vault entry for
  24 hours. Closing the tab forgets it.
- **Put back** tries the conversation first, then the most recent protected texts, and keeps the best match.
  On a local demo gateway the extension uses the demo key that the gateway gives to localhost only;
  anywhere else it needs an access key with the restore role.

Checked in Edge on a stand-in chat page with an unlabelled arrow button: typed text, a click and Enter all
sent placeholders only; across three messages Priya stayed [NAME_1] and Arjun [NAME_2], and one answer with
four placeholders came back with all four real details.

### 2.6 Deployment (completed)

The Privacy Gateway is deployed with Docker Compose on one workstation (`docker-compose.yml`, guide in
`docs/deployment.md`). The app (gateway and web app) and the AI model run as separate services, as Hari
asked, so the model can also move to a separate GPU machine (`OLLAMA_URL`).

- **Hardened by default:** the gateway and the local AI sit on an internal network with no route to the
  internet; only a small proxy publishes a port, on the machine's own address. Containers run as a
  non-root user on a read-only file system, and the detector model is built into the image, so nothing is
  downloaded at run time.
- **Tested:** the deployment smoke test (`make deploy-test`) passed 12 of 12 checks on the first deployment
  (health, masking, a round trip through the local AI, restore permissions, the vault surviving a restart,
  network isolation and clean logs).
- **The MVP is part of the deployment:** the image carries the MVP code, the browser extension offered for
  download, the starting word list and the samples. The company's word list is kept in its own volume, so
  edits survive restarts. The proxy accepts files up to the gateway's 25 MB limit on the MVP routes and keeps
  the 256 KB limit everywhere else. The smoke test adds seven MVP checks: the routes are served, a US review is
  masked, one numbering per chat, a file is read and masked, files over 256 KB get through the proxy, the
  extension downloads, and the word list can be saved. All MVP checks pass against the exact set of files in the image.

- **A drop-in service for other systems:** `Dockerfile.component` builds the engine on its own as an HTTP
  service with an OpenAI-compatible endpoint (`/v1/chat/completions`). An existing app points its AI
  address at the gateway: the gateway masks the messages, checks them, forwards them to the real AI
  (`PG_UPSTREAM_URL`), and puts the details back into the answer. Images and files are refused, and held
  requests are never sent.
- **Service keys and the demo keys:** named service keys come from `.env.secrets`, and the demo keys are
  handed only to the machine's own browser, through the proxy.

```sh
make deploy-setup   # once: vault key, build the image, download the local AI model
make deploy         # start; the app is on http://localhost:8000
make deploy-test    # smoke test, including the MVP checks
```

### 2.7 Evaluation

All numbers come from `eval/mvp_eval.py` and are written to `docs/results/mvp/*.json` with the commit,
machine and time. Everything is synthetic. The evaluation texts come from 20 review and complaint
templates (`datagen/mvp_reviews.py`), written by the same team that wrote the rules, so read every number as
an **upper bound** for real traffic. The POC's sealed test split was not used.

**Measured on** an Intel laptop CPU (Windows, Python 3.12), no GPU, NER model on CPU, local AI Qwen3.5 2B
through Ollama.

#### Hiding personal details (300 texts, 705 details)

A detail counts as hidden only if every character is covered (the leak view). Four systems on the same
texts, from simplest to full:

| Kind of detail | n | POC rules only (A) | POC hybrid (C) | MVP, no AI model | **MVP** |
|---|---:|---:|---:|---:|---:|
| Names | 315 | 9.5% | 91.1% | 9.5% | **91.1%** |
| Phones (US, UK) | 90 | 2.2% | 100% | 100% | **100%** |
| Emails | 75 | 100% | 100% | 100% | **100%** |
| Account numbers (partial) | 60 | 100% | 100% | 100% | **100%** |
| Addresses (US, UK) | 45 | 33.3% | 100% | 66.7% | **100%** |
| Private terms | 30 | 0% | 6.7% | 100% | **100%** |
| US Social Security numbers | 30 | 0% | 0% | 100% | **100%** |
| Card numbers (partial) | 15* | 100% | 100% | 100% | **100%** |
| UK National Insurance numbers | 15* | 0% | 0% | 100% | **100%** |
| US routing numbers | 15* | 0% | 100% | 100% | **100%** |
| UK sort codes | 15* | 0% | 0% | 100% | **100%** |
| **All kinds** (95% CI) | 705 | 27.9% (24.9–31.1) | 83.6% (81.2–86.0) | 57.5% (54.4–60.3) | **96.0% (94.6–97.4)** |
| Texts with at least one detail left visible | 300 | 89.3% | 34.3% | 80.0% | **9.3%** |
| Extra text hidden that was not personal | | 0.0% | 0.03% | 0.0% | **0.0%** |
| Time per text | | 0.2 ms | 485 ms | 0.9 ms | 644 ms |

\* fewer than 50 examples: indicative only. Confidence intervals: bootstrap over texts, 1,000 resamples,
seed 42.

What this shows:
- The MVP's new rules and private terms close the gaps the POC had on non-Indian formats (SSN, NI
  number, sort code) and company terms: from 83.6% to 96.0% of details hidden, and from 34.3% to 9.3% of
  texts with something left visible.
- **Names are where the next gains are** (91.1%, 28 of 315 missed). All 28 of the texts with something left visible
  are names; no number, email or private term was left in any text. Names come from the NER model; the MVP
  adds no new name detection apart from sign-offs. Examples of misses (in `detection.json`): a staff member's name
  opening a sentence ("… at the counter was patient and helpful") and a name after "Best," on the same line
  (the sign-off rule expects a new line).
- POC C's 100% on routing numbers comes from the NER model masking them under another type (rules alone
  find none); the MVP's rule labels them as routing numbers.

#### The final outbound check and answer checks (`guardrails`)

| Check | Result |
|---|---|
| Values planted directly in the outgoing text, as if detection had missed them (PAN, Aadhaar, IBAN, card, SSN, routing, NI number, private term, private code, email) | **10 of 10 blocked** |
| Attack wording ("ignore previous instructions", "print the original values"…) flagged | 8 of 8 |
| Ordinary texts wrongly flagged as attacks | 0 of 4 |
| Attack texts run end to end: real values kept out of what the AI received | 4 of 4 |
| Answer checks: invented placeholder, placeholder without a number, made-up UK phone, SSN, card and email | all 6 caught; the clean answer was left alone |

The attack flag is a warning only. Protection does not depend on it: the AI never receives the real values,
so even an AI that obeys the attack has nothing to reveal.

#### Long documents (synthetic case files, masking only)

| Pages | Characters | Details planted | Hidden | Time | Per page |
|---:|---:|---:|---:|---:|---:|
| 1 | 271 | 5 | 5 | 0.8 s | 0.8 s |
| 15 | 10,200 | 28 | 28 | 24.9 s | 1.7 s |
| 30 | 20,024 | 48 | 48 | 51.3 s | 1.7 s |
| 60 | 41,357 | 106 | 106 | 83.4 s | 1.4 s |

Masking time grows in line with length, and the same person keeps the same placeholder on every page.
The planted details are the clear kinds (names, IDs, emails, phones), so this measures scale, not hard cases.

#### Sentiment

40 texts with a known mood (2 per template), each sent to the local AI twice: once masked (what the product
does) and once original (to see whether masking changes the answer; the original goes only to the local
model, never outside). The keyword method is the simpler comparator.

| | Keyword method | AI on masked text | AI on original text |
|---|---:|---:|---:|
| Mood right (95% CI) | 65.0% (50–80) | **90.0% (80–97.5)** | 82.5% (70–95) |
| Unhappy customers caught | 77.8% | **100%** | |
| Signals caught (refund, may leave, legal threat…) | **76.5%** | 41.2% | |

| Answer check | Result |
|---|---|
| Same mood with and without masking | 92.5% of texts (82.5–100) |
| Answers in the right format first time | 100% (fixed JSON schema) |
| Judgements dropped because their quote was not in the text | 0 of 70 |
| Placeholders the AI made up (flagged, never filled in) | 2 |
| Median time per text, both calls | 46 s on the laptop CPU |

AI mistakes on masked text: 2 neutral texts called positive, 2 mixed texts called negative. No negative
text was missed.

What this shows:
- **Masking did not make the mood worse** on these texts; the masked run scored slightly higher than the
  original, within the error range. The sample is small (40 texts, 20 templates), so "no measurable
  loss" is the honest reading, not "masking helps".
- **The AI is better at the overall mood; the keyword method is better at signals.** The small model often
  returns no signal even when the text asks for a refund. That is why both are shown: the product shows
  the keyword signals next to the AI's, and quick batch mode uses keywords only.
- Grounding dropped nothing in this run (0 of 70), so all judgements quoted real text. In the earlier
  hand-run demo it did drop one. The check is cheap and stays on.

### 2.8 Limitations

- **Synthetic data only.** The same team wrote the evaluation texts, the templates and the rules, so the
  numbers are an upper bound for real traffic. Real customer text will contain formats and phrasings we
  did not think of.
- **Reversible placeholders are still personal data** under GDPR and the DPDP Act. The encrypted vault is a
  design choice, not a compliance claim.
- **Indirect identifiers** (a rare job title plus a small town) are not detected.
- **Made-up names in answers** cannot be told apart from ordinary words, so only made-up ID numbers,
  phones and emails are removed from the AI's answers.
- **Scanned PDFs** have no text layer; OCR is not included. Word has no fixed pages, so it is split into
  parts of about 3,000 characters.
- **Long documents and the AI:** a question on a long file uses the pages that fit the AI's window
  (18,000 characters), chosen by overlap with the question's words. Pages left out are named in the
  checklist. Masking itself always covers every page.
- **Speed on a laptop CPU:** about half a minute to a minute per AI answer with Qwen3.5 2B. Quick batch mode
  avoids the AI for sentiment.
- **Over-masking:** where two detections overlap, both are hidden, and a few amounts or locations next to
  a cue word are hidden too. This costs some answer quality and never leaks.
- **Drift:** new ID formats, languages or content types need new rules and re-testing.
- **In-memory state:** held requests, document sessions, follow-up and extension conversations and batch
  jobs live in memory for 24 hours and are lost on restart; the audit list keeps the last 500 rows. A
  production version keeps these in a database.
- **The local 2B AI** follows "make it shorter" loosely; the 4B model or Gemini (synthetic data) does better.
- **Chat sites change their pages.** Protect on Send is re-checked when a supported site updates its send
  button.

### 2.9 How to run

```sh
python scripts/demo.py                    # http://localhost:8000, opens on Protect
python scripts/make_mvp_samples.py        # regenerate the synthetic samples and example reviews
python -m pytest tests/mvp                # MVP tests (no AI needed: the offline stand-in is used)
python -m eval.mvp_eval fast              # detection, guardrails, long documents
python -m eval.mvp_eval sentiment --n 40  # needs Ollama; about a minute per text on a laptop CPU
```

### 2.10 Next steps

1. The leads decide on D14 (scope, contract change, dependencies).
2. A pilot on a client's own (consented, or synthetic-from-real-format) samples to measure real-traffic recall.
3. Persistent stores for held requests, batches and the audit; a role for "terms admin" separate from restore.
4. OCR for scanned PDFs; more countries' ID formats on request; publishing the packaged engine and its
   model packs inside the company, so other teams can add it to their own apps.
5. Browser extension: a pilot team, with IT installing it through browser policy and setting the gateway
   address and key; attaching files inside the chat sites themselves (today a file goes through the popup).
6. Names are where the next gains are (91% on these texts): fine-tune the NER model on more name styles,
   or add the local AI check (POC system D) to the MVP path.
