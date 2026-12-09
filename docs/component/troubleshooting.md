# Troubleshooting

Start with `privacy-gateway doctor`. It prints what is installed, which model pack would load, the
vault and checker state and which settings are set, without printing any value. `doctor --self-test`
masks one made-up sentence with each ready detector. Exit code 1 means not ready.

## Installing

| Symptom | Cause | Fix |
|---|---|---|
| `pip install` of the package name finds a different project or nothing | The package is not published on a public index, and the name there belongs to an unrelated project | Install from the wheel file: `pip install privacy_gateway-0.1.0-py3-none-any.whl` |
| `pip` refuses the wheel for your Python | The wheel needs Python 3.11 or newer, below 3.15 | Use a supported interpreter |
| `error: the service needs the wheel's [server] extra` on `serve` | The `[server]` extra is not installed | `pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"` |
| `ImportError` naming `langchain-core` | The LangChain wrapper needs its optional dependency | Install the `[langchain]` extra |

## The hybrid detector and model packs

| Symptom | Cause | Fix |
|---|---|---|
| `ModelUnavailable` at `Gateway()`, or `error: ... no detector model was found` from the command line | No model pack is installed | `privacy-gateway pack install <pack folder or archive>`, then `privacy-gateway doctor`. Or use `Gateway("rules")` on purpose |
| `ModelUnavailable` saying a model pack was found but the libraries that run it are not installed | The pack is installed and the `[ner]` extra is not (core install, then `pack install`) | `pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"` |
| `ModelPackError: model pack file does not match its manifest` | The pack is damaged or was partly copied | Reinstall from the archive. `privacy-gateway pack verify` re-hashes it |
| `ModelPackError` naming `PG_MODEL_PACK_SHA256` | The pack is not the pinned one, or the pin is not 64 hex characters | Install the pinned pack, or correct the pin |
| The first call takes many seconds | The model loads on first use (13 to 26 s on the one machine measured) | Pass `preload=True`, or wait for `/health` to return 200 in the service |
| The process is killed while loading | Not enough memory. Hybrid used about 1.9 GB resident on the one machine measured; 1 GiB was not enough for the container | Give it 3 GB |
| `ModelUnavailable` naming a folder | `PG_MODEL_PACK` or `model_pack` points at a folder without `manifest.json`, `model.onnx` or `tokenizer.json`. This stops the start; there is no quiet fallback to another model | Point it at a pack folder, or unset it and use `privacy-gateway pack install` |
| `ModelPackConflict` (a `ModelUnavailable`) | A second, different pack was asked for while a model is loaded. One pack is loaded per process | Use one pack per process, or start another process |
| A long text takes minutes | Hybrid speed is roughly linear in length: about 173 s for 100,000 characters on the one machine measured | Split the text, or use rules for IDs only |

## Holds and blocks

| Symptom | Cause | Fix |
|---|---|---|
| Most short prompts are held with `leftover_scan` and `long_digit_run` | The default `letters` profile holds any run of eight or more digits: dates written as digits, order numbers | Try `hold_profile="chat"`, or allow `long_digit_run` on purpose. See [holds-and-errors.md](holds-and-errors.md) |
| `Held` with `request_id == ""` | `chat` and `commit` keep no map for a held request | Use `Conversation.commit(keep_held_map=True)` if a reviewer must restore |
| `EgressBlocked` on text you already masked | An ID is still visible: the text was edited after masking, or you passed the original text | Pass the `Redacted` result or its `text` |
| `EgressBlocked` on your own support email or phone number | The outgoing check sees every email and phone number | Put the value on a `Policy` allow list, or in `PG_ALLOW_VALUES` |
| Your company or product name is masked as a name | The name model treats it as a person | Put it on the allow list |
| `UnsupportedMessage` | A message carries an image, audio, a file or an unknown field | Remove it. Content that cannot be checked is refused |
| Words in a system prompt are masked | `system_messages="full"` runs the name model on instructions | Use the default `"rules"` unless customer text is in the system prompt |

## Restoring

| Symptom | Cause | Fix |
|---|---|---|
| `UnknownRequest` after `chat` | `chat` deletes the map once the reply is restored | Pass `keep_map=True` and `forget` it yourself |
| `UnknownRequest` after a restart | The vault was in memory | Set a vault path and key |
| `UnknownRequest` a day later | The map expired (24 hours by default) | Raise the TTL, or restore sooner |
| HTTP 404 `unknown_request` with a valid id | The id was made with another caller key | Use the same key |
| A placeholder is still in the restored text and `complete` is false | The LLM invented a placeholder, dropped its number, or the reply was cut off | Check `invented`, `ambiguous` and `leftover`. Nothing is guessed |
| A masked number comes back as a string in tool arguments | A number that was masked becomes a placeholder string | Convert it after restoring |
| A streamed reply shows a broken placeholder | Chunks were restored one by one | Use `StreamRestorer` |

## The service

| Symptom | Cause | Fix |
|---|---|---|
| The service exits at start with one line naming a variable | A setting is wrong. It is never replaced by a default | Fix the variable. `privacy-gateway serve --check` validates without starting |
| It refuses to start without keys | No caller keys are set | Set `PG_API_KEYS`, or `PG_NO_AUTH=true` on purpose |
| `error: PG_API_KEYS: every key must be at least 16 characters`, or `... still holds the placeholder from a template` | A caller key is short, or the template value was never replaced | Set a long random key. `privacy-gateway init --env-file <file>` writes one |
| 401 `invalid_api_key` | Missing or wrong `Authorization: Bearer` key | Send one of the caller keys |
| 400 `unsupported_parameter` | A top-level chat field that is neither forwarded nor dropped | Remove it, or list it in `PG_FORWARD_FIELDS` (its strings are then masked with the rules only and checked for IDs) |
| 400 `bad_request` with `param` `model` or `logit_bias` | `model` is not an id (it has a space or other text in it), or a `logit_bias` key is not a token id | Send the model id as the provider writes it; use token ids (digits) as `logit_bias` keys |
| 413 `too_large` | Body over `PG_MAX_BODY_BYTES` or text over `PG_MAX_TEXT_CHARS` | Send less, or raise the limit |
| 413 `too_large` although the text is short | With the hybrid detector each message, text part and tool call counts as at least 200 characters, because each costs a run of the name model | Send a shorter history, or raise `PG_MAX_TEXT_CHARS` and accept the longer masking time |
| 422 `held` after adding a tool or a stop sequence | The strings in `stop`, `tools`, `tool_choice` and `response_format` are masked and read by the hold logic like a system message. An example value with eight or more digits holds the request | Change the example, or allow the reason with `PG_ALLOW_HELD` |
| 429 `busy` | More than `PG_MAX_CONCURRENCY` requests for over 10 seconds | Retry after the `Retry-After` time, or raise the limit if the machine has spare cores |
| 503 `no_upstream` | `PG_UPSTREAM_URL` is not set | Set it. `/v1/redact`, `/v1/restore` and `/v1/guard` work without it |
| 502 `upstream_unreachable` or `upstream_error` | The LLM could not be reached, timed out or answered an error | Check the URL, the key and `PG_UPSTREAM_TIMEOUT` |
| 503 `vault_full` | The vault holds its maximum of live maps | Forget finished requests, lower the TTL or raise `PG_VAULT_MAX_ENTRIES` |
| `/health` does not answer right after start (connection refused) | `serve` and the images load the model before they open the port | Wait. The image's own health check allows 60 s; the compose and Kubernetes files allow 120 s. 503 `loading` appears only with `create_app()` under your own web server |
| Streaming clients get one event | The reply is restored whole, then sent | Expected. Token-by-token streaming is not offered by the service |

## The vault

| Symptom | Cause | Fix |
|---|---|---|
| `VaultConfigError` about a path without a key | A file vault needs its key | Set the key. `privacy-gateway init --env-file PATH` makes one |
| `VaultConfigError`: must be 64 hex characters | The key has the wrong length or characters | `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| Old maps cannot be read after changing the key | Maps are encrypted under the old key | Keep the key with the vault file. Rotation is not provided |

## The checker

| Symptom | Cause | Fix |
|---|---|---|
| The checker never changes anything | It is unreachable, its model is not pulled, or its host was refused as not local. Each case keeps the mask | `privacy-gateway doctor` and the keyed `/health` show the state |
| Health shows `refused_remote` | The checker URL is not loopback or a private address | Run the checker inside your network. `PG_CHECKER_ALLOW_REMOTE=true` only for an endpoint you run yourself |

## Still stuck

Report it with the version (`privacy-gateway --version`), the detector, the pack name, how it runs,
and a made-up input that shows the problem. Never put real personal data in a report. See
[../../SECURITY.md](../../SECURITY.md) for suspected vulnerabilities.
