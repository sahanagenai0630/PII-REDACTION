# Configuration

Every environment variable the component reads, with its default and its effect.

In Python most of these are constructor arguments of `Gateway` instead; see
[python-api.md](python-api.md). The HTTP service and the CLI read the environment.
`privacy-gateway serve --env-file PATH` reads `KEY=VALUE` lines from a file first; variables already
set in the environment win over the file.

Rules that apply to every variable:

- A wrong value stops the start with one line that names the variable. It is never replaced by a
  default.
- Booleans accept `true`, `false`, `1`, `0`, `yes` and `no`. Exception: `PG_CHECKER_ALLOW_REMOTE`
  accepts only `true`.
- An empty value counts as not set.
- No error message, log line or `doctor` output shows the value of a variable.

`privacy-gateway doctor` lists which of these variables are set, by name only.
`privacy-gateway serve --check` validates the service settings and exits.

## Detector and behaviour

Read by the service and by `privacy_gateway.config.GatewayConfig.from_env()`.

| Variable | Default | Effect |
|---|---|---|
| `PG_DETECTOR` | `hybrid` | `hybrid`: rules plus the name model; needs a model pack and refuses to start without one. `rules`: no model; names and addresses are not found reliably |
| `PG_CHECKER` | `false` | Switch on the optional local checker LLM. Only with `PG_DETECTOR=hybrid` |
| `PG_HOLD_PROFILE` | `letters` | `letters` (the evaluated behaviour) or `chat` (holds fewer short prompts; see [chat-profile.md](chat-profile.md)) |
| `PG_DEFAULT_LANG` | guessed per text | `en`, `hi`, `hi-Latn`, `de`, `fr` or `es`. Skips the language guess |
| `PG_ALLOW_VALUES` | none | Comma-separated literal values that are never masked, such as your own support address. The outgoing check ignores them too |

## The HTTP service

Read by `privacy-gateway serve` and `privacy_gateway.server`. Full behaviour: [http-api.md](http-api.md).

| Variable | Default | Effect |
|---|---|---|
| `PG_API_KEYS` | none | Comma-separated keys callers send as `Authorization: Bearer <key>`, at least 16 characters each. The service refuses to start without keys unless `PG_NO_AUTH=true`, and refuses a template value such as `replace-with-...` |
| `PG_API_KEYS_FILE` | none | A file with caller keys, one per line; lines starting with `#` are ignored. Added to `PG_API_KEYS` |
| `PG_NO_AUTH` | `false` | Run without caller keys, on purpose. `/v1/restore` then returns real values to anyone who can reach the port |
| `PG_UPSTREAM_URL` | none | Base URL of the answering LLM, `http://` or `https://`, for example `https://llm.example/v1`. Needed for chat and for the upstream model list. A plain `http://` URL to a host that is not loopback or private logs a warning at start |
| `PG_UPSTREAM_API_KEY` | none | The answering LLM's key. Callers never see it |
| `PG_UPSTREAM_API_KEY_FILE` | none | Read that key from a file. Setting both this and `PG_UPSTREAM_API_KEY` is an error |
| `PG_UPSTREAM_MODEL` | none | Send this model name whatever the caller asked for |
| `PG_UPSTREAM_TIMEOUT` | `120` | Seconds to wait for the answering LLM. A positive number |
| `PG_SYSTEM_MESSAGES` | `rules` | `rules`: `system` and `developer` messages are your own instructions, so only IDs are masked in them. `full`: run the name model on them too; use this if customer text is put into the system prompt |
| `PG_ALLOW_HELD` | `false` | `false`: a held request is never sent. `true`: held requests are sent anyway (not recommended). A comma-separated list of hold reasons and leftover kinds, such as `long_digit_run`: a held request is sent only when every reason is covered |
| `PG_KEEP_MAPS` | `false` | Keep the placeholder map after a chat request, for a later `/v1/restore`, until it is forgotten or expires. Default: the map is deleted as soon as the reply is restored |
| `PG_FORWARD_FIELDS` | none | Comma-separated extra top-level chat fields to forward to the LLM. Their strings are masked with the rules only (no name model) and checked for IDs. Any other unknown field is refused |
| `PG_REMASK_KNOWN` | `true` | `true`: a value that got a placeholder in one message is masked wherever else it appears in the request, also where the detector missed it. `false`: a detail is masked only where the detector finds it |
| `PG_MAX_BODY_BYTES` | `2000000` | Largest request body. Over it: 413 |
| `PG_MAX_TEXT_CHARS` | `50000` | Most characters of text to mask in one request, and the longest text `/v1/restore` accepts. With the hybrid detector each message, text part and tool call counts as at least 200 characters. Over it: 413, before any detector runs. Nothing is truncated |
| `PG_MAX_CONCURRENCY` | `4` | Requests masked at the same time. Others wait up to 10 seconds, then get 429 `busy` |

The `_FILE` variants exist so a key can be a mounted secret instead of an environment value:
`PG_API_KEYS_FILE`, `PG_UPSTREAM_API_KEY_FILE` and `PG_VAULT_KEY_FILE`.

Host, port and TLS files are options of `privacy-gateway serve` (`--host`, `--port`, `--ssl-certfile`,
`--ssl-keyfile`), not variables. See [cli.md](cli.md).

## Model pack

| Variable | Default | Effect |
|---|---|---|
| `PG_MODEL_PACK` | the installed, active pack | Folder of the model pack to load. Wins over everything installed |
| `PG_MODEL_PACK_SHA256` | none | Pin: the SHA-256 of the pack's `manifest.json`. A pack with any other manifest is refused every time it is read. A value that is not 64 hex characters refuses every pack |
| `PG_MODEL_BACKEND` | `auto` | `onnx`: a model pack on ONNX Runtime. `torch`: the original PyTorch checkpoint through the `gliner` package (the `[torch]` extra; what the evaluation ran on). `auto`: a pack when one is found, otherwise `torch` when `gliner` is installed. Read at import |
| `PG_HOME` | the user data folder | Where installed packs are kept: `<PG_HOME>/packs`. Default on Linux: `$XDG_DATA_HOME/privacy-gateway`, or `~/.local/share/privacy-gateway`. On macOS: `~/Library/Application Support/privacy-gateway`. On Windows: `%LOCALAPPDATA%\privacy-gateway`. The macOS and Windows paths are untested |

See [model-packs.md](model-packs.md).

## Vault

Read when a `Gateway` is built without vault arguments, and by the service.

| Variable | Default | Effect |
|---|---|---|
| `PG_VAULT_PATH` | none | Keep placeholder maps in this encrypted SQLite file, so they survive a restart. Without it the maps live in memory and are gone when the process ends. Needs a key |
| `PG_VAULT_KEY` | a random key per process (memory vault only) | The vault key: 64 hex characters (256 bits). A path without a key is refused |
| `PG_VAULT_KEY_FILE` | none | A file holding the hex key. Used when `PG_VAULT_KEY` is not set |
| `PG_VAULT_TTL_SECONDS` | `86400` | How long a placeholder map is kept, in seconds. 1 or more; 0 or a negative number is refused |
| `PG_VAULT_MAX_ENTRIES` | `100000` | The most live placeholder maps. Beyond it a new request fails (`VaultFull`, HTTP 503 `vault_full`) |

Make a key with `python3 -c "import secrets; print(secrets.token_hex(32))"`, or let
`privacy-gateway init --env-file PATH` write one.

## Checker

Only used with `PG_CHECKER=true` or `Gateway(checker=True)`.

| Variable | Default | Effect |
|---|---|---|
| `PG_CHECKER_URL` | `http://127.0.0.1:11434` | The Ollama server that runs the checker LLM. It is sent original text, so it must be inside your network |
| `PG_CHECKER_MODEL` | `qwen3.5:4b` | The checker model. If it is not installed, the closest installed model of the same family is used |
| `PG_CHECKER_ALLOW_REMOTE` | not set | `true` accepts a checker host that is not loopback or a private address. Without it such a host is refused and the detail stays masked |

## Older names (aliases)

These names came from the proof of concept and still work. When both names are set, the `PG_` name
wins.

| Older name | Current name |
|---|---|
| `PII_MODEL_PACK` | `PG_MODEL_PACK` |
| `PII_MODEL_BACKEND` | `PG_MODEL_BACKEND` |
| `PRIVACY_GATEWAY_HOME` | `PG_HOME` |
| `VAULT_PATH` | `PG_VAULT_PATH` |
| `VAULT_KEY` | `PG_VAULT_KEY` |
| `VAULT_TTL_SECONDS` | `PG_VAULT_TTL_SECONDS` |
| `VAULT_MAX_ENTRIES` | `PG_VAULT_MAX_ENTRIES` |
| `OLLAMA_URL` | `PG_CHECKER_URL` |
| `OLLAMA_MODEL` | `PG_CHECKER_MODEL` |

## Other variables the package touches

| Variable | Effect |
|---|---|
| `ORT_DISABLE_TELEMETRY` | Set to `1` by the package before ONNX Runtime is imported, so the runtime sends no usage data. A value you set yourself is kept |
| `XDG_DATA_HOME`, `LOCALAPPDATA` | Standard operating-system variables, used to find the default pack folder when `PG_HOME` is not set |
| The variable you name in `api_key_env` | `OpenAICompatible(..., api_key_env="LLM_API_KEY")` reads the LLM key from the variable you name. The library has no fixed name for it |

## Evaluation settings: not supported for change

These variables exist because the evaluation code needed them. They set detection thresholds. The
published results were measured with the defaults, and nothing else has been measured. Changing one
changes what is masked or held, and no result in this repository then applies. They are not part of
the supported configuration and may be removed.

| Variable | Default | What it is |
|---|---|---|
| `PII_MODEL_ID` | `urchade/gliner_multi_pii-v1` | The checkpoint the `torch` backend loads |
| `PII_MODEL_THRESHOLD` | `0.35` | The name model's detection threshold |
| `HOLD_LOW` | `0.50` | Lower edge of the uncertain band that holds a text |
| `HOLD_HIGH` | `0.70` | Upper edge of that band |
| `HINGLISH_NAME_MIN` | `0.85` | The confidence a name needs in a Hinglish text |
| `ESCALATE_LOW` | `0.50` | Lower edge of the band the checker is asked about |
| `ESCALATE_HIGH` | `0.85` | Upper edge of that band |
| `ESCALATE_TIMEOUT` | `30` | Seconds to wait for the checker |

## Values read at import

Most variables are read when a `Gateway` or the service is built. These are read once, when the
package's modules are imported, so setting them later in the same process has no effect:

`PG_MODEL_BACKEND`, `PII_MODEL_BACKEND`, `PII_MODEL_ID`, `PII_MODEL_THRESHOLD`, `HOLD_LOW`,
`HOLD_HIGH`, `HINGLISH_NAME_MIN`, `ESCALATE_LOW`, `ESCALATE_HIGH`, `ESCALATE_TIMEOUT`.

Because an env file is read after import, `privacy-gateway serve --env-file` refuses a file that sets
one of them: set it in the real environment instead.

Also read at import, with a second read later: `OLLAMA_URL` and `OLLAMA_MODEL` are read at import,
while `PG_CHECKER_URL` and `PG_CHECKER_MODEL` are read again on every checker call, so the `PG_`
names also work when set after import.

## A minimal service configuration

```bash
PG_API_KEYS=<a long random key>
PG_UPSTREAM_URL=https://llm.example/v1
PG_UPSTREAM_API_KEY=<the LLM's key>
PG_DETECTOR=hybrid
PG_MODEL_PACK=/var/lib/privacy-gateway/packs/gliner-multi-pii-v1-fp16
PG_VAULT_PATH=/data/vault.db
PG_VAULT_KEY=<64 hex characters>
```

A commented template is in `deploy/component/env.example`.
