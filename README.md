# Privacy Gateway

Privacy Gateway hides private details in text before the text reaches an LLM, and puts them back in the
answer. It is a component you call inside your own pipeline: a Python package, with an optional HTTP
service and container for systems that are not written in Python. It is not a firewall and not a hosted
service, and it ships no LLM.

```
Your text:        I am Rajesh Kumar, PAN AKRPK4821M, call me on +91 98450 12763.
Sent to the LLM:  I am [NAME_1], PAN [PAN_1], call me on [PHONE_1].
LLM reply:        Dear [NAME_1], we will call you on [PHONE_1] today.
Restored reply:   Dear Rajesh Kumar, we will call you on +91 98450 12763 today.
```

Status: version 0.1.0, pre-1.0. Evaluated on synthetic bank and insurance letters only. Tested on
Linux x86-64; macOS and Windows are untested. All data in this repository is made up.

## Quickstart (rules only, no model)

The package is not published on a public index. Build the wheel from this repository, or use the wheel
file you were given.

```bash
uv build                                             # writes dist/privacy_gateway-0.1.0-py3-none-any.whl
pip install dist/privacy_gateway-0.1.0-py3-none-any.whl
```

```python
from privacy_gateway import EgressBlocked, Gateway, Held

gw = Gateway("rules")  # rules only: IDs and contact details. Names only next to a cue such as "Dear": not reliable.

masked = gw.redact("PAN ABCPN1234F, email priya.nair@example.com, mobile +91 98765 43210.")
print(masked.text)  # PAN [PAN_1], email [EMAIL_1], mobile [PHONE_1].

try:
    gw.guard(masked)  # raises Held or EgressBlocked: do not send the text then
except (Held, EgressBlocked):
    raise SystemExit("not sent")

reply = "We wrote to [EMAIL_1]."  # what your LLM answered
print(gw.restore(masked.request_id, reply).text)  # We wrote to priya.nair@example.com.
```

Names, addresses and dates of birth need the hybrid detector: the `[ner]` extra and a model pack.
See [docs/component/quickstart.md](docs/component/quickstart.md).

## Ways to use it

| Form | One command | You provide |
|---|---|---|
| Library | `pip install dist/privacy_gateway-0.1.0-py3-none-any.whl` | Python 3.11 to 3.14; your own LLM call |
| Library with the name model | `pip install "dist/privacy_gateway-0.1.0-py3-none-any.whl[ner]"` then `privacy-gateway pack install <pack archive>` | The model pack file (about 600 MB) |
| HTTP service | `privacy-gateway serve --env-file <file>` (needs the `[ner,server]` extras) | Caller keys, the URL of your LLM, TLS in front |
| Container, slim | `make component-slim` (515 MB image) | A model pack mounted at `/pack` |
| Container, full | `make component-full PACK=<pack folder>` (1.65 GB image) | Nothing to mount; the pack is inside |

The service speaks the OpenAI chat-completions format, so an existing client changes its base URL and
its key. No image is published to a registry yet: images are built locally. Details and trade-offs:
[docs/product/delivery.md](docs/product/delivery.md) and
[docs/component/container.md](docs/component/container.md).

## What it finds

| Region | Found by rules (with a checksum where the format has one) |
|---|---|
| India | PAN, Aadhaar, IFSC, UPI ID, mobile numbers |
| EU | IBAN, German tax ID, French NIR, Spanish DNI/NIE, German, French and Spanish phone numbers |
| United States | Social Security number, ITIN, EIN, ABA routing number, passport number, phone numbers |
| Anywhere | Payment cards, email addresses, account, policy and claim numbers, dates of birth |

Names and addresses are found by the name model (the hybrid detector). The rules detector finds
them only next to a cue phrase such as "Dear" or "Name:", which is not reliable. Languages
evaluated: English, Hindi, Hinglish, German, French and Spanish. The full table is in
[docs/component/entities.md](docs/component/entities.md).

## Measured results

All on synthetic letters, hybrid detector (system C in the evaluation), CPU only.

- Sealed test split (392 letters in wording the rules were not written against, scored once):
  93.1% of labelled details fully masked, 95.6% of their characters, precision 96.1%.
- Names on the sealed test split: 90.7% of characters masked, against a 92% target. The target was missed.
- 45% of test letters were held for a person. Among the letters that were sent, 51 personal values
  would have reached the LLM. Hindi in Devanagari is the weakest language: 68.3% of details masked.
- Dev split (396 letters, same templates the rules were written against, so an upper bound): 99.8% of
  details masked, precision 98.3%, 0 values observed outbound.

Sources: [docs/results/test_results.md](docs/results/test_results.md),
[docs/results/test/report.md](docs/results/test/report.md),
[docs/results/test/privacy_run_careful.md](docs/results/test/privacy_run_careful.md),
[docs/results/dev_results.md](docs/results/dev_results.md). How the evaluation was run:
[docs/poc/README.md](docs/poc/README.md).

## Limits

- No guarantee that every private detail is found. Detection of names and addresses is statistical.
- Results are on synthetic data. They are not evidence of performance on real traffic.
- The United States rules were added after the evaluation and have unit tests only.
- Not detected: passwords, API keys and tokens, card expiry and CVV, IP and MAC addresses, driver's
  licence and medical record numbers, health details. UK formats are not covered.
- The outgoing check looks for IDs only, not names or addresses.
- With the default hold profile, short chat prompts are held often. See
  [docs/component/chat-profile.md](docs/component/chat-profile.md).
- Reversible placeholders are still personal data. Protect the vault and its key.
- No certification, no compliance statement, no penetration test. See [SECURITY.md](SECURITY.md).

The full list is in [docs/component/limits.md](docs/component/limits.md).

## Documentation

| For | Read |
|---|---|
| Using the component | [docs/component/index.md](docs/component/index.md): quickstart, Python API, HTTP API, CLI, configuration, model packs, container, holds and errors, security, troubleshooting |
| Installing the wheel | [PACKAGE.md](PACKAGE.md), the readme that ships inside the wheel |
| Runnable examples | [examples/README.md](examples/README.md) |
| Deciding whether to adopt it | [docs/product/one_pager.md](docs/product/one_pager.md), [docs/product/comparison.md](docs/product/comparison.md), [docs/product/delivery.md](docs/product/delivery.md) |
| A security review | [docs/product/security_review_answers.md](docs/product/security_review_answers.md), [docs/component/security.md](docs/component/security.md), [SECURITY.md](SECURITY.md) |
| Testing it on your own sample | [docs/product/evaluation_kit.md](docs/product/evaluation_kit.md) |
| Decisions the owner still has to make | [docs/product/open_decisions.md](docs/product/open_decisions.md) |
| The evaluation and the original proof of concept | [docs/poc/README.md](docs/poc/README.md), [docs/findings.md](docs/findings.md), [docs/dataset_card.md](docs/dataset_card.md) |
| Changes and licences | [CHANGELOG.md](CHANGELOG.md), [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) |

## Repository layout

```
privacy_gateway/   the component: the only folder that is packaged into the wheel
docs/component/    reference documents for the component
docs/product/      product documents: one-pager, delivery, comparison, open decisions
deploy/component/  docker compose, Kubernetes (untested) and systemd files for the service
examples/          runnable examples for the library and the service
api/ app/ ui/ eval/ evaluation/ datagen/   the proof of concept around the component (not packaged)
docs/results/      the measured results
tests/             unit, contract, security and evaluation tests
```

## Development

```bash
uv sync --locked                                   # Linux; macOS and Windows untested
HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy --strict privacy_gateway api eval
```

The licence of this software has not been chosen yet; see
[docs/product/open_decisions.md](docs/product/open_decisions.md). Third-party licences are in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
