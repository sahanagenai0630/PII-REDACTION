# privacy-gateway

Hide private details in text before it reaches an LLM, and put them back in the answer. It is a
component you call inside your own pipeline, not a separate service or firewall.

Status: 0.1.0, proof of concept. Evaluated on synthetic bank and insurance letters in English, Hindi,
Hinglish, German, French and Spanish.

## What it finds

| Region | By rules (with checksums where one exists) |
|---|---|
| India | PAN, Aadhaar, IFSC, UPI, mobile numbers |
| EU | IBAN, German tax ID, French NIR, Spanish DNI/NIE, DE/FR/ES phone numbers |
| United States | Social Security number, ITIN, EIN, ABA routing number, passport number, phone numbers |
| Anywhere | Payment cards, email addresses, account, policy and claim numbers, dates of birth |

Names and addresses come from the model. The India and EU rules were scored in the evaluation; the
United States rules were added afterwards and have unit tests only. Not covered: US driver's licences
(the format differs by state) and identifiers of other countries.

## Install

```bash
pip install privacy-gateway            # rules, placeholders, vault, outgoing check, LLM client
pip install "privacy-gateway[ner]"     # adds the name and address model runtime (no PyTorch)
privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz
privacy-gateway doctor
```

The model weights are not in the Python package. They come as a *model pack* (about 600 MB) that is
installed from a file, so nothing is downloaded at run time and the model can be replaced without
changing your code.

## Use

```python
from privacy_gateway import Gateway, OpenAICompatible

gw = Gateway()  # rules + the installed model pack

masked = gw.redact("Call Eleanor Whitfield on 07700 900123.")
masked.text  # "Call [NAME_1] on [PHONE_1]."
masked.held  # True when a person should look before it is sent

gw.guard(masked.text)  # raises EgressBlocked if an ID is still visible
reply = my_llm(masked.text)  # your own LLM call
gw.restore(masked.request_id, reply).text  # real values back in the answer
```

Or the three steps around one call, with any OpenAI-compatible endpoint:

```python
llm = OpenAICompatible("https://llm.example/v1", "model-name", api_key_env="LLM_API_KEY")
gw.chat([{"role": "user", "content": "..."}], llm).text
```

`llm` can be any function that takes the message list and returns text, so other SDKs and agent
frameworks plug in the same way.

## Choices

| | |
|---|---|
| `Gateway()` | Hybrid detector: rules for IDs, the model for names, addresses and dates of birth. Refuses to start without a model pack. |
| `Gateway("rules")` | Rules only, no model. **Names and addresses are not found.** |
| `Gateway(checker=True)` | Also asks a local LLM (Ollama at `OLLAMA_URL`) about uncertain detections. It is sent the original text, so it must be inside your network. |
| `Gateway(vault_path=..., vault_key=...)` | Keeps placeholder maps in an encrypted SQLite file. Default: in memory. |

## As a service (for systems not written in Python)

```bash
pip install "privacy-gateway[ner,server]"
PG_API_KEYS=<key callers send> PG_UPSTREAM_URL=https://llm.example/v1 privacy-gateway serve
```

It speaks the OpenAI chat-completions format, so an existing client or agent framework changes only
its base URL to `http://<gateway>:8000/v1` and its key to one of `PG_API_KEYS`.

| Endpoint | What it does |
|---|---|
| `POST /v1/chat/completions` | Masks the request, checks it, forwards it to `PG_UPSTREAM_URL`, restores the reply |
| `POST /v1/redact`, `/v1/restore`, `/v1/guard` | The three steps on their own |
| `GET /health` | Ready or not; no key needed, no content |

- Tool-call arguments and tool results are masked and restored too.
- Images, audio and files are refused: they cannot be checked.
- A request the gateway is unsure about is not sent: HTTP 422, code `held`.
- `"stream": true` works, but the reply arrives as one event, because it is restored whole.
- `system` and `developer` messages are treated as your own instructions: IDs are masked in them, the
  name model is not run. Set `PG_SYSTEM_MESSAGES=full` if you put customer text there.

As a container (`Dockerfile.component`): `slim` (511 MB, mount a model pack at `/pack`) or `full`
(1.64 GB, pack inside). All settings are in `privacy_gateway/server.py`.

## What it does not include

No LLM and no user interface. Reversible placeholders are still personal data: protect
the vault and its key accordingly.
