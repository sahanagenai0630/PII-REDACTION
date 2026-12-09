# Examples

Small scripts that show how to put Privacy Gateway into your own pipeline. Every value in them is
made up. None of them needs a network connection or an LLM key unless the table says so: where an
LLM is needed, a local stub function stands in for it.

Run them from the repository root, with the package installed:

```bash
pip install privacy_gateway-0.1.0-py3-none-any.whl   # the wheel file; or, in this repository: uv sync
python examples/01_rules_quickstart.py
```

| File | Shows | Needs |
|---|---|---|
| `01_rules_quickstart.py` | The three steps by hand: `redact`, `guard`, `restore`, then `forget` | nothing extra |
| `02_hybrid_with_pack.py` | The hybrid detector, which also finds names and addresses | `[ner]` extra and a model pack; says so and exits 0 without them |
| `03_chat_with_callable.py` | `Gateway.chat` with your own function as the LLM | nothing extra |
| `04_conversation_rag.py` | A question and retrieved documents with one shared numbering | nothing extra |
| `05_handle_held.py` | What `Held` and `EgressBlocked` mean and how to handle them | nothing extra |
| `06_persistent_vault.py` | The encrypted file vault: restore after a restart | nothing extra |
| `07_policy_allow_list.py` | A `Policy` that leaves your own public address visible | nothing extra |
| `08_streaming_restore.py` | Restoring a reply that arrives in chunks | nothing extra |
| `09_async.py` | `AsyncGateway` in asyncio code | nothing extra |
| `10_service_curl.sh` | The HTTP service with `curl`: redact, guard, restore, forget | a running service |
| `11_openai_sdk_via_service.py` | An OpenAI-SDK application behind the service | `openai`, a running service, an LLM endpoint |
| `12_langchain_via_service.py` | A LangChain application behind the service | `langchain-openai`, a running service, an LLM endpoint |
| `client.ts` | A small `fetch` client for `/v1/redact`, `/v1/guard`, `/v1/restore` and `/v1/forget` | a running service |

## The rules detector does not find names

Examples 01 and 03 to 09 use `Gateway("rules")` so that they run anywhere, with no model. The rules
find identifiers and contact details. They find names and addresses only next to a cue phrase such
as "Dear" or "Name:", which is not reliable. In your own
pipeline use `Gateway()` (the hybrid detector) with a model pack, as in example 02, unless your
text holds no names.

## What is tested

- `tests/unit/test_examples.py` runs 01 and 03 to 09 on every test run. It checks that each exits
  with code 0 and that none of the made-up private values appears in a line the script prints as
  "sent to the LLM".
- 02 was run by hand with the fp16 model pack. The test runs it only to check that it exits
  with code 0 and a clear message when no pack is found.
- `10_service_curl.sh` was run by hand against the slim container image in rules mode.
- 11 and 12 are **not run** by any test and were not run against a real LLM. They are guarded: when
  their SDK is not installed they print what to install and exit.
- `client.ts` is **untested**. It passes the TypeScript compiler's strict type check; it has never
  been run against a service.
