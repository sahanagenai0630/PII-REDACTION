# privacy-gateway

Hide private details in text before it reaches an LLM, and put them back in the answer. It is a
component you call inside your own pipeline, not a firewall and not a hosted service. It ships no LLM.

## Status

- Version 0.1.0, pre-1.0. The API may change between minor versions (see `docs/component/versioning.md`).
- Tested on Linux x86-64. macOS and Windows are untested.
- Python: 3.11, 3.12, 3.13 and 3.14 (`>=3.11,<3.15`). On 7 December 2026, on one Linux x86-64
  machine, the wheel was installed with `pip` into a fresh environment on 3.11.15, 3.12.13, 3.13.13
  and 3.14.4, and a rules redact and a hybrid redact with the fp16 pack ran on each. The whole
  repository test suite ran on 3.11; the unit, security, packaging and usability tests ran on 3.12,
  3.13 and 3.14 as well. The CI workflow is set up for the same four versions and has not been run
  on GitHub yet.
- Evaluated on synthetic bank and insurance letters in English, Hindi, Hinglish, German, French and
  Spanish. No real personal data was used.

## Install

The package is not published on PyPI, and the project of that name on the public index is a different,
unrelated project. Install from the wheel file you were given or built (`uv build` in the repository):

```bash
pip install privacy_gateway-0.1.0-py3-none-any.whl               # rules, placeholders, vault, outgoing check, LLM client
pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"        # adds the name model runtime (ONNX Runtime, no PyTorch)
pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]" # adds the HTTP service
privacy-gateway doctor                                           # what is installed and what would load
```

The model weights are not in the Python package. They come as a model pack, a separate archive of
about 600 MB, installed from a file. Nothing is downloaded at run time.

```bash
privacy-gateway pack install gliner-multi-pii-v1-fp16-1.0.0.tar.gz --sha256 <manifest digest>
```

The manifest digest of the fp16 pack, version 1.0.0, is
`686a7bc47f5a696f72eee8d4ed1b87174781f1da5e2adfb2b633c120735ec749`. `docs/component/model-packs.md`
explains how to pin it. Compare it with the digest you were given through a different channel than
the archive: the hashes inside a pack prove the files are intact, not who made them.

### Where the documents are

This file is the readme inside the wheel. The wheel holds the code only. The reference documents
(`docs/component/`), the product documents (`docs/product/`), the test results they quote, the
runnable examples (`examples/`), the deployment files (`deploy/component/`) and
`Dockerfile.component` are in the source archive `privacy_gateway-0.1.0.tar.gz`, which is delivered
next to the wheel. Unpack it and read `docs/component/index.md` first. Every `docs/component/...`
path in this file, in an error message or in `--help` is a path inside that archive. Paths under
`tests/`, `runs/`, `eval/` and the other files under `docs/` are in the source repository only.

## First example: rules only

This works straight after installing the wheel. The rules detector finds IDs and contact details. It
does not find names or addresses reliably: only next to a cue phrase such as "Dear" or "Name:".

<!-- runnable: rules -->
```python
from privacy_gateway import Gateway

gw = Gateway("rules")

masked = gw.redact("PAN ABCPN1234F, email priya.nair@example.com, mobile +91 98765 43210.")
print(masked.text)
print(masked.held)
```

<!-- output -->
```text
PAN [PAN_1], email [EMAIL_1], mobile [PHONE_1].
False
```

## The three steps around your own LLM call

Mask, check, send, restore. `gw.guard(masked)` is the check: it raises `Held` when the gateway is not
sure the text is clean, and `EgressBlocked` when an ID is still visible. In both cases do not send.

<!-- runnable: rules -->
```python
from privacy_gateway import EgressBlocked, Gateway, Held


def my_llm(prompt: str) -> str:  # stands in for your own LLM call
    return "We will write to [EMAIL_1] today."


gw = Gateway("rules")
masked = gw.redact("Please update the email to priya.nair@example.com for PAN ABCPN1234F.")

try:
    gw.guard(masked)
except Held as held:
    print("held:", held.reasons)  # a person should look; nothing is sent
    gw.forget(masked.request_id)
except EgressBlocked as blocked:
    print("blocked:", blocked.types)  # an ID is still visible; nothing is sent
    gw.forget(masked.request_id)
else:
    reply = my_llm(masked.text)
    restored = gw.restore(masked.request_id, reply)
    print(restored.text)
    print(restored.complete)
    gw.forget(masked.request_id)  # delete the placeholder map now
```

<!-- output -->
```text
We will write to priya.nair@example.com today.
True
```

Or the same steps in one call, with any OpenAI-compatible endpoint. `chat` refuses to send a held
conversation and deletes the placeholder map as soon as the reply is restored.

```python
from privacy_gateway import Gateway, OpenAICompatible

gw = Gateway("rules")
llm = OpenAICompatible("https://llm.example/v1", "model-name", api_key_env="LLM_API_KEY")
reply = gw.chat([{"role": "user", "content": "..."}], llm)
reply.text
```

`llm` can be any function that takes the message list and returns text, so other SDKs and agent
frameworks plug in the same way.

## Names and addresses: needs the [ner] extra and a model pack

```python
from privacy_gateway import Gateway

gw = Gateway()  # hybrid: rules plus the installed model pack. Refuses to start without a pack.
gw.redact("Call Eleanor Whitfield on 07700 900123.").text  # "Call [NAME_1] on [PHONE_1]."
```

The first call loads the model (see Requirements). One model pack is loaded per process.

## Ways to deploy

| Form | Who it is for | What you get | Size | What you must provide |
|---|---|---|---|---|
| Library | Python pipelines and agent code | `Gateway`, `AsyncGateway`, `StreamRestorer`, `Policy`, the CLI | about 43 MB installed (rules only); about 241 MB with `[ner,server]` | Your own LLM call; a model pack for names and addresses |
| HTTP service | Systems not written in Python; existing OpenAI clients | `privacy-gateway serve`: an OpenAI-compatible `/v1/chat/completions`, plus `/v1/redact`, `/v1/guard`, `/v1/restore`, `/v1/forget`, `/v1/models`, `/health` | as the library with `[ner,server]` | Caller keys, the upstream LLM URL and key, TLS in front when not on loopback |
| Slim image plus pack | Teams that replace the model on their own schedule | The service in a container, no model inside | 515 MB image, plus the pack | A model pack folder mounted read-only at `/pack` |
| Full image | Teams that want one artefact | The service with the pack baked in | 1.65 GB image | Nothing to mount |

Images are built locally from `Dockerfile.component` (linux/amd64 only was built and run). No image is
published to a registry. See `docs/component/container.md` and `deploy/component/`.

## Requirements

Measured in December 2026 on one 8-core machine under load. Treat every figure as a rough guide for
that machine, not as a benchmark.

| What | Figure |
|---|---|
| Core install (rules only) | about 43 MB |
| Install with `[ner,server]` | about 241 MB |
| Model pack (fp16) | about 600 MB on disk |
| Installing the pack | about 15 s |
| First hybrid call (model load) | 13 to 26 s |
| A one-line prompt, hybrid, after loading | about 250 ms |
| A 100,000-character text, hybrid | about 173 s |
| Resident memory, hybrid | about 1.9 GB |
| Resident memory, rules only | about 45 MB |

CPU only. No GPU is needed or used. Throughput under concurrent load is untested.

## What is and is not detected

| Region | Found by rules (with a checksum where the format has one) |
|---|---|
| India | PAN, Aadhaar, IFSC, UPI ID, mobile numbers |
| EU | IBAN, German tax ID, French NIR, Spanish DNI/NIE, German, French and Spanish phone numbers |
| United States | Social Security number, ITIN, EIN, ABA routing number, passport number, phone numbers |
| Anywhere | Payment cards, email addresses, account, policy and claim numbers, dates of birth |

Names and addresses are found by the name model, so reliably only by the hybrid detector. The rules
detector finds them only next to a cue phrase such as "Dear" or "Name:", which is not reliable.

Not detected:

- passwords, API keys and tokens;
- card expiry dates and CVV codes;
- IP and MAC addresses;
- driver's licence numbers and medical record numbers;
- health details and other free-text sensitive information;
- UK identifier formats (National Insurance number, NHS number): UK formats are not covered;
- identifiers of countries other than those in the table.

The outgoing check (`guard`) looks for IDs only. It does not look for names or addresses, because
they have no fixed shape.

Short chat prompts are over-masked and held often under the default `letters` hold profile, which was
built for letters. See `docs/component/chat-profile.md` for the opt-in `chat` profile and its measurements.

## Measured results and limits

Hybrid detector (system C in the evaluation). All on synthetic letters. Sources: `docs/results/` in the
repository.

| Measure | Sealed test split (392 letters) | Dev split (396 letters) |
|---|---|---|
| Share of labelled details fully masked | 93.1% | 99.8% |
| Share of characters of labelled details masked | 95.6% | 99.9% |
| Precision (share of masks on a real detail) | 96.1% | 98.3% |
| Names: share of characters masked (target 92%) | 90.7%, target missed | 99.9% |
| Share of letters with a detail not fully masked, before review | 25.3% | 1.3% |
| Share of letters held for a person | 45% | 43% |
| Personal values that would have been sent | 51 | 0 |

- The dev letters share sentence templates with the letters the rules were written against. Read the
  dev column as an upper bound. The sealed test split was scored once and is the fair result.
- Hindi in Devanagari is the weakest language: 68.3% of details masked on the test split, and 86.7% of
  Hindi test letters had a detail not fully masked.
- The United States rules were added after the evaluation. They are unit-tested only and have no score.
- The fp16 model pack gave the same detections as the PyTorch model on 396 of 396 dev letters
  (`scripts/compare_model_packs.py`; the report is produced per release and is not in the wheel).
- The `chat` hold profile was not part of the sealed test run.

No guarantee is given that every private detail is found. The component reduces what reaches an LLM;
it does not make a system compliant with any law or standard by itself.

## Settings

Library settings are constructor arguments. The service and the CLI read environment variables. The
complete table, with every variable and default, is `docs/component/configuration.md`.

| `Gateway(...)` argument | Service variable | Default | Effect |
|---|---|---|---|
| `detector` | `PG_DETECTOR` | `hybrid` | `hybrid` or `rules`. Hybrid refuses to start without a model pack |
| `model_pack` | `PG_MODEL_PACK` | the installed, active pack | Folder of the pack to load |
| `checker=True` | `PG_CHECKER` | off | A local LLM double-checks uncertain detections. It is sent original text and is refused when not local |
| `hold_profile` | `PG_HOLD_PROFILE` | `letters` | `letters` (evaluated) or `chat` (holds fewer short prompts) |
| `default_lang` | `PG_DEFAULT_LANG` | guessed | `en`, `hi`, `hi-Latn`, `de`, `fr` or `es` |
| `policy` | `PG_ALLOW_VALUES` (allow list only) | mask everything found | Types to mask, values to leave visible, values and detectors to add |
| `vault_path`, `vault_key` | `PG_VAULT_PATH`, `PG_VAULT_KEY` or `PG_VAULT_KEY_FILE` | in memory | Keep placeholder maps in an encrypted SQLite file |
| `vault_ttl` | `PG_VAULT_TTL_SECONDS` | 86400 | Seconds a placeholder map is kept |
| `on_event` | (the service logs events) | none | Called with counts, reason names and timings. Never text |
| | `PG_API_KEYS`, `PG_UPSTREAM_URL`, `PG_UPSTREAM_API_KEY` | none | Service only: caller keys and the answering LLM |

## Vault and retention

- Each request's placeholder map is encrypted with AES-256-GCM. The request id is bound into the
  encryption, so a row copied under another id does not decrypt.
- Default: in memory, gone when the process ends, with a random key per process.
- With a vault path and key: an owner-only SQLite file that survives restarts. A path without a key is
  refused.
- A map expires after 24 hours by default. `gw.forget(request_id)` deletes it at once.
- `gw.chat` and the service's chat endpoint delete the map as soon as the reply is restored. On the
  manual path (`redact`, then `restore`) you call `forget` yourself.
- The vault holds at most 100,000 live maps by default. When it is full a request fails; it is not
  sent without a map.
- Key rotation, a KMS and a shared database vault are not provided. You can pass your own store that
  implements `put`, `get` and `delete`.

## What `restore` returns

`gw.restore(request_id, text)` returns a `Restored`:

| Field | Meaning |
|---|---|
| `text` | The text with real values put back |
| `restored` | Placeholders that were put back |
| `unrestored` | In the map but absent from the text. Normal: the LLM did not mention them |
| `invented` | Placeholder-shaped but not in the map. Left as written, never guessed |
| `ambiguous` | No number, such as `[NAME]`. Left as written, never guessed |
| `leftover` | Half a placeholder, such as `[NAME_1`. The text was cut off or mangled |
| `complete` | True when `invented`, `ambiguous` and `leftover` are all empty |

`restore(..., strict=True)` raises `RestoreIncomplete` instead of returning an incomplete result.

## What ships in the package, and what does not

| Where | What |
|---|---|
| In the component (this package) | Rules and hybrid detection, placeholders, the hold logic, the outgoing check, restore, the encrypted vault, policy (mask, allow, deny, extra detectors), events, async and streaming helpers, the HTTP service, the CLI, model pack install and verification |
| In the demo platform only | Answer verification, secrets and prompt-injection scan, UK recognisers, client terms, roles, audit log, review queue |
| Not built | A review user interface for the component, a shared database vault, KMS integration and key rotation, single sign-on, high availability, signed model packs, metering |

The demo platform is a separate application that shows the component in use. Its extra features are
not part of this package and were not part of the evaluation.

## What it does not include

- No LLM. You configure the answering LLM.
- No user interface.
- No compliance certification of any kind, and no penetration test.
- Reversible placeholders are still personal data: whoever holds the vault and its key can read the
  real values. Protect both.
- A vault that holds card numbers stays in PCI DSS scope. Masking the text sent to the LLM does not
  take the system that stores the vault out of scope.
