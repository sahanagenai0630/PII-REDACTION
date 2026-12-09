# HTTP API

The component as a small HTTP service, for systems that are not written in Python. It runs inside
your own network, next to the application that calls it. It ships no LLM: you point it at yours.

```
pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner,server]"
PG_UPSTREAM_URL=https://llm.example/v1 PG_API_KEYS=<your key> privacy-gateway serve
```

It speaks the OpenAI chat-completions format, so an existing OpenAI client changes its base URL and
its key, nothing else. A machine-readable description is in [openapi.yaml](openapi.yaml). The
service does not serve interactive docs (`/docs` and `/openapi.json` return 404).

All example values on this page are made up.

## Endpoints

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/v1/chat/completions` | Mask the request, check it, forward it to the LLM, restore the reply |
| GET | `/v1/models` | The model the operator fixed, or the upstream's model list reduced to ids |
| POST | `/v1/redact` | Mask one text and keep its placeholder map |
| POST | `/v1/restore` | Put real values back into text that carries placeholders |
| POST | `/v1/guard` | Check that no ID is visible in a text |
| POST | `/v1/forget` | Delete a placeholder map now |
| DELETE | `/v1/requests/{request_id}` | The same as `/v1/forget` |
| GET | `/health` | Whether the service is ready |
| GET, POST | `/v1/embeddings`, `/v1/completions`, `/v1/responses` | Not implemented: 404 `unsupported_endpoint`. Nothing is passed through |

Any other path returns 404 `not_found`. A known path with the wrong method returns 405
`method_not_allowed` with an `Allow` header.

## Authentication

Every endpoint except `/health` needs a caller key:

```
Authorization: Bearer <one of PG_API_KEYS>
```

A missing or wrong key gives 401 `invalid_api_key`. The caller's key is never sent to the LLM; the
service uses `PG_UPSTREAM_API_KEY` there.

The service refuses to start without keys unless `PG_NO_AUTH=true` is set on purpose. Without keys
anyone who can reach the port can call `/v1/restore`, which returns real values.

A key read from the environment or a key file must have at least 16 characters. A value left over
from a template (`replace-with-...`, `changeme`, `<your key>`) is refused, for the caller keys and
for `PG_UPSTREAM_API_KEY`. `privacy-gateway init --env-file <file>` writes a file with a new random
key.

### Placeholder maps belong to the key that made them

A placeholder map can only be restored or forgotten with the key that created it. Any other key
gets 404 `unknown_request` for the same request id, exactly as if the id did not exist. With
`PG_NO_AUTH=true` all callers share one owner.

Inside the vault and in the log, the owner of a map is a short name derived from the key with
HMAC-SHA-256, never the key and never a plain hash of it. With a file vault the name is derived
under the vault key, so a map is still found after a restart. With maps in memory the name is new
for every process. If you pass your own vault object to `create_app`, the name is also new for
every process, so maps kept there cannot be restored through the service after a restart.

## Headers on every response

| Header | Value |
| --- | --- |
| `Cache-Control` | `no-store` |
| `X-Content-Type-Options` | `nosniff` |

## POST /v1/chat/completions

Request: an OpenAI chat-completions body.

```json
{
  "model": "any-model",
  "messages": [
    {"role": "system", "content": "You answer for the bank."},
    {"role": "user", "content": "Please write to meera.iyer@example.com about card 4539 1488 0343 6467."}
  ],
  "temperature": 0
}
```

What the LLM receives:

```json
{
  "model": "any-model",
  "messages": [
    {"role": "system", "content": "You answer for the bank."},
    {"role": "user", "content": "Please write to [EMAIL_1] about card [CARD_1]."}
  ],
  "temperature": 0,
  "stream": false
}
```

Response: the LLM's reply, unchanged except that placeholders are replaced by the real values.

```json
{
  "id": "cmpl-1",
  "object": "chat.completion",
  "choices": [
    {
      "index": 0,
      "finish_reason": "stop",
      "message": {"role": "assistant", "content": "I have written to meera.iyer@example.com."}
    }
  ]
}
```

Response headers:

| Header | Meaning |
| --- | --- |
| `x-privacy-gateway-request-id` | An id for this request, for your logs. Its placeholder map is already deleted unless `PG_KEEP_MAPS=true` |
| `x-privacy-gateway-masked` | How many private details were masked, repeats included |
| `x-privacy-gateway-unrestored` | How many distinct placeholders in the reply could not be put back: invented by the LLM, written without a number (`[NAME]`), or cut off. `0` means the reply is complete |

### Messages

Every message is rebuilt from the fields the gateway can mask or check. Nothing is copied through.

| Field | Treatment |
| --- | --- |
| `role` | Must be a short word such as `user` or `assistant` |
| `content` | Text, `null`, or a list of `{"type": "text", "text": ...}` parts. Masked. Other keys of a part are not forwarded |
| `tool_calls` | Each call is rebuilt as `{id, type, function: {name, arguments}}`. `arguments` must be a JSON string. Its string values are masked together in one detector run, each read with its key in front (`customer name: Rajesh Kumar`); up to four short values in which that run found nothing are read once more on their own. Keys and numbers are masked when the rules find an ID in them |
| `function_call` | The older single-call form, treated the same way |
| `name`, function `name` | Identifiers: sent as written, so they must be 1 to 128 characters from letters, digits and `_ . : -`, and the request is refused if a detector finds a private detail in one. On a message that is not a tool result, `name` may be a participant, so the name model reads it too; role words such as `supervisor`, `researcher` or `user_proxy` are accepted without asking it |
| `tool_call_id`, tool-call `id` | Issued by the LLM and sent as written. Only the ID rules read them. A UUID or a hex string of 24 to 64 characters, with or without a word prefix such as `chatcmpl-tool-`, is accepted as it is |
| `refusal`, `reasoning_content`, `reasoning` | Text, masked like content |
| an unknown field that carries nothing (`null`, `""`, `[]`, `{}`) | Left out. Providers put such fields on the assistant messages they return (`"annotations": []`, `"audio": null`), so a reply message can be sent back as history unchanged |
| anything else (an `audio` object, image, audio and file parts, an unknown field with a value) | Refused with 400 `unsupported_content` |

Messages with role `system` or `developer` are your own instructions. By default only IDs are
masked in them and the name model is not run (`PG_SYSTEM_MESSAGES=rules`). Set
`PG_SYSTEM_MESSAGES=full` if you put customer text into the system prompt.

One numbering is shared by the whole request: `[NAME_1]` is the same person in every message.

A value that got a placeholder in one message is masked wherever else it appears in the request as
a whole word, also where the detector missed it. So is one word of a longer name (`Priya` after
`Priya Nair`) when it is written with a capital inside a sentence. At the start of a sentence a
capital proves nothing (`Mark this as urgent` after `Mark Stone`), so there the word is left to the
detector. The step can still replace an ordinary capitalised word that is also part of a masked
name (`the Stone bridge`). `PG_REMASK_KNOWN=false` turns the step off: a detail is then masked only
where the detector itself finds it.

### Top-level fields

| Group | Fields | Treatment |
| --- | --- | --- |
| Forwarded as numbers, switches and ids | `model`, `temperature`, `top_p`, `n`, `max_tokens`, `max_completion_tokens`, `seed`, `presence_penalty`, `frequency_penalty`, `logprobs`, `top_logprobs`, `logit_bias`, `parallel_tool_calls`, `reasoning_effort` | Type-checked, then read by the outgoing check. A wrong type gives 400 `bad_request` with `param`. `null` is left out. `model` must be an id (letters, digits and `. _ : / @ + = -`, no spaces); the keys of `logit_bias` must be token ids (digits) |
| Forwarded as text | `stop`, `tools`, `tool_choice`, `response_format` | Type-checked and masked (see below), then read by the outgoing check |
| Handled by the gateway | `messages`, `stream`, `stream_options` | `messages` is masked. `stream` is always sent to the LLM as `false` (see Streaming). `stream_options` is not forwarded |
| Dropped | `user`, `metadata`, `store`, `safety_identifier`, `prompt_cache_key` | Removed without an error. They identify the end user or tag the request for the provider, and the answer does not depend on them |
| Refused | every other field | 400 `unsupported_parameter` with `param` naming the field |

`model` is replaced by `PG_UPSTREAM_MODEL` when that is set.

`stop`, `tools`, `tool_choice` and `response_format` are your own words, like a system message, and
they are masked the same way. Every string and key in them is read by the rules, so an ID or a
contact detail becomes a placeholder. Every value the messages of this request already hide is
hidden there too: after `Eleanor Whitfield` became `[NAME_1]` in a message, a stop sequence
`"\nEleanor Whitfield:"` is sent as `"\n[NAME_1]:"`, which is also what the LLM now writes. The
name model is not run on these fields, so a name that appears only in a tool definition is not
found. Two things are not masked:

- a function or schema `name`. It goes out as written, and the request is refused with 400
  `unsupported_content` if a private detail is found in it;
- a number. An ID written as a JSON number is caught by the outgoing check: 422 `egress_blocked`.

The hold logic reads these strings as well. An example value with eight or more digits in a row in
a tool definition holds the request like the same digits in a message would.

`PG_FORWARD_FIELDS` is the operator's list of extra fields to forward, for example
`PG_FORWARD_FIELDS=service_tier`. A listed field is forwarded also when it is one of the dropped
fields. Its strings are masked with the rules and the known values, like the four fields above, and
it is read by the outgoing check. The name model is not run on it, and names and addresses are not
IDs: only list fields that never carry customer text.

### Checks before anything is sent

1. The text to mask is counted (see Limits). More than `PG_MAX_TEXT_CHARS` gives 413 `too_large`. No detector has run at that point.
2. The messages are masked, then the text fields (`stop`, `tools`, `tool_choice`, `response_format` and the operator's extra fields).
3. The complete outgoing body is checked, field by field. An ID still visible gives 422 `egress_blocked`; `field` names the top-level field and `types` the ID types. Nothing is sent.
4. If the hold logic is unsure about any masked text, the request gives 422 `held` and nothing is sent. `PG_ALLOW_HELD` can allow chosen reasons.

### Streaming

`"stream": true` is accepted. The gateway calls the LLM without streaming, restores the whole
reply, and sends it as one `chat.completion.chunk` event followed by `data: [DONE]`. A placeholder
cut in half across two chunks could not be restored, so the reply is not passed on piece by piece.
The first byte therefore arrives when the LLM has finished. Errors are returned as ordinary JSON
responses with their status code, never inside the event stream.

### The reply

The gateway restores `content` (text or a list of text parts), `reasoning_content`, `reasoning`,
`refusal`, the `arguments` of each tool call and of `function_call`. Other fields of the reply are
returned as the LLM sent them. A reply that is not chat-completions shaped gives 502
`upstream_error`.

### Placeholder maps

The map of a chat request is deleted as soon as the reply is restored, and on every failure. A held
or blocked request never stores one. With `PG_KEEP_MAPS=true` the map is kept until it expires
(`PG_VAULT_TTL_SECONDS`), so `/v1/restore` can be called later with the request id; a held request
then returns its `request_id` in the error so a reviewer can use it.

## GET /v1/models

With `PG_UPSTREAM_MODEL` set, the list holds that one model and the LLM is not called. Otherwise
the service asks the LLM for its list and returns only the ids. Without `PG_UPSTREAM_URL` and
without `PG_UPSTREAM_MODEL` it returns 503 `no_upstream`.

```json
{"object": "list", "data": [{"id": "any-model", "object": "model", "created": 0, "owned_by": "upstream"}]}
```

## POST /v1/redact

Request:

```json
{"text": "Write to meera.iyer@example.com.", "lang": "en"}
```

`lang` is optional: `en`, `hi`, `hi-Latn`, `de`, `fr` or `es`. It is guessed when left out.

Response:

```json
{
  "text": "Write to [EMAIL_1].",
  "request_id": "0b3a0d3a-5607-473a-8507-c27fdd4da085",
  "held": false,
  "hold_reasons": [],
  "leftovers": [],
  "lang": "en",
  "spans": [{"start": 9, "end": 31, "type": "EMAIL", "placeholder": "[EMAIL_1]", "source": "rule"}]
}
```

`spans` hold offsets into the text you sent, never the values. A held text is returned with
`"held": true`, not refused: check that flag before you send the text anywhere, and do not send a
held text without a person looking at it. `/v1/guard` does not replace this check. It knows nothing
about the hold and answers `{"ok": true}` for a held text in which no ID is visible. The placeholder
map is kept until you forget it or it expires.

## POST /v1/restore

Request:

```json
{"request_id": "0b3a0d3a-5607-473a-8507-c27fdd4da085", "text": "I wrote to [EMAIL_1] and [NAME_4]."}
```

Response:

```json
{
  "text": "I wrote to meera.iyer@example.com and [NAME_4].",
  "restored": ["[EMAIL_1]"],
  "unrestored": [],
  "invented": ["[NAME_4]"],
  "ambiguous": [],
  "leftover": [],
  "complete": false
}
```

`unrestored` lists placeholders of this request that the text did not mention. `invented` lists
placeholder-shaped text that is not in the map; it is left as written. `ambiguous` lists
placeholders without a number. `leftover` lists half-written placeholders such as `[NAME_`.
`complete` is true when `invented`, `ambiguous` and `leftover` are all empty. An unknown, forgotten or expired id, or one made with another key,
gives 404 `unknown_request`. A text longer than `PG_MAX_TEXT_CHARS` gives 413 `too_large`: restore a
long document in pieces.

## POST /v1/guard

Request: `{"text": "Card [CARD_1] was charged."}`. Response: `{"ok": true}`.

If the rules still see an ID in the text, the response is 422 `egress_blocked` with `types`. This
check finds IDs (card numbers, national IDs, emails, phone numbers). It does not find names, and it
does not know whether `/v1/redact` held the text: the `held` flag of that reply is a separate check
that you make yourself.

## POST /v1/forget and DELETE /v1/requests/{request_id}

Request for `/v1/forget`: `{"request_id": "0b3a0d3a-5607-473a-8507-c27fdd4da085"}`. The DELETE form
takes the id in the path and no body. Response: `{"forgotten": true}`.

An unknown id, or one made with another key, gives 404 `unknown_request`.

## GET /health

Without a key, only the status:

```json
{"status": "ok"}
```

With a valid key (or with `PG_NO_AUTH=true`):

```json
{
  "status": "ok",
  "version": "0.1.0",
  "detector": "hybrid",
  "model_loaded": true,
  "pack": "gliner-multi-pii-v1-fp16",
  "vault": "memory",
  "hold_profile": "letters",
  "upstream_configured": true,
  "checker": "off"
}
```

The status code is 200 when the detector is ready. Started with `privacy-gateway serve` or from one
of the images, the service loads the model before it opens the port, so until then a connection is
refused and `/health` never answers 503. The answer 503 with `"status": "loading"` only appears
when you run `create_app()` under your own web server without loading the model first.
`pack` is `null` for the rules detector. `vault` is `memory` or `file`.
`checker` is `off`, or the checker's state: `ready`, `refused_remote`, `unreachable` or `no_model`.
With the checker on, the keyed call makes one short status request to the checker.

## Errors

Every error has the same shape. The message is written by the gateway and never repeats request or
reply text. Text from the LLM's own error responses is never passed on.

```json
{"error": {"message": "missing or wrong gateway key", "type": "privacy_gateway_error", "code": "invalid_api_key"}}
```

| Status | Code | When | Extra fields |
| --- | --- | --- | --- |
| 400 | `bad_request` | The body is not a JSON object, holds `NaN` or `Infinity`, or holds text that is not valid Unicode (a lone surrogate escape); a field is missing or has the wrong type; `Content-Length` is not a number; or a message is not shaped like a chat message | `param` for a top-level field |
| 400 | `unsupported_content` | A message carries something that cannot be masked or checked: an image, audio or file part, an unknown message field with a value, tool arguments given as an object, an identifier that holds a private detail. Also a function or schema name in `tools`, `tool_choice` or `response_format` that holds one | `param` for a top-level field |
| 400 | `unsupported_parameter` | A top-level chat field that is neither forwarded nor dropped, and not in `PG_FORWARD_FIELDS` | `param` |
| 401 | `invalid_api_key` | Missing or wrong caller key. Sent with `WWW-Authenticate: Bearer` | |
| 404 | `not_found` | No such endpoint | |
| 404 | `unknown_request` | No placeholder map for this request id and this key | |
| 404 | `unsupported_endpoint` | `/v1/embeddings`, `/v1/completions` or `/v1/responses` | |
| 405 | `method_not_allowed` | Wrong method. Sent with `Allow` | |
| 413 | `too_large` | The body is over `PG_MAX_BODY_BYTES`, or the text to mask or restore counts for more than `PG_MAX_TEXT_CHARS` (see Limits) | `limit`, `unit` (`bytes` or `characters`) |
| 422 | `held` | The gateway is not sure every private detail is hidden. Nothing was sent | `reasons`, `leftovers`, `hint`; `request_id` only when a map was kept (`PG_KEEP_MAPS=true`) |
| 422 | `egress_blocked` | An ID is still visible after masking. Nothing was sent | `types`; `field` on chat requests |
| 429 | `busy` | The request could not start within 10 seconds because `PG_MAX_CONCURRENCY` others were running. Sent with `Retry-After` | |
| 429 | `upstream_rate_limited` | The LLM answered 429. `Retry-After` is passed on when it is a number of seconds up to one day | `upstream_status` |
| 500 | `internal_error` | An unexpected error in the gateway. The log holds the error type and the code location, no text | |
| 502 | `upstream_error` | The LLM answered with another error status, or its reply was not JSON or not in the expected format | `upstream_status` for an error status |
| 502 | `upstream_unreachable` | The LLM could not be reached or timed out | |
| 503 | `no_upstream` | `PG_UPSTREAM_URL` is not set | |
| 503 | `upstream_unavailable` | The LLM answered 503. `Retry-After` is passed on as for 429 | `upstream_status` |
| 503 | `vault_full` | Too many placeholder maps are being kept. Forget some or wait. Sent with `Retry-After` | |

Other statuses raised by the web framework use the same envelope with code `http_error`.

`reasons` and `leftovers` are names such as `leftover_scan` and `long_digit_run`, never values.
`hint` is a short sentence saying what the caller can do.

OpenAI client libraries retry 429 and 5xx responses on their own and honour `Retry-After`. A 422 is
not retried: the same text would be held or blocked again.

## Limits

| Setting | Default | Effect |
| --- | --- | --- |
| `PG_MAX_BODY_BYTES` | 2000000 | Largest request body. Checked against `Content-Length` first, then while the body is read, so a body without a length is not buffered whole. Over the limit: 413 |
| `PG_MAX_TEXT_CHARS` | 50000 | Most characters of text to mask in one request, and the longest text `/v1/restore` accepts. For chat this counts every string and key in `messages`, in `stop`, `tools`, `tool_choice` and `response_format`, and in the operator's extra fields. With the hybrid detector every separately masked text also counts as at least 200 characters (see below). Over the limit: 413, before any detector runs |
| `PG_MAX_CONCURRENCY` | 4 | Requests that mask text or wait for the LLM at the same time. Others wait up to 10 seconds, then get 429 `busy` with `Retry-After: 2` |
| `PG_UPSTREAM_TIMEOUT` | 120 | Seconds to wait for the LLM. After that: 502 `upstream_unreachable` |
| open connections | 16 x `PG_MAX_CONCURRENCY`, at least 64 | `privacy-gateway serve` only. Beyond it the web server itself answers 503 in plain text, before the request is read |

`/v1/restore` and `/v1/forget` run in the same worker threads as masking and count against
`PG_MAX_CONCURRENCY`. `/health` does not, and it keeps answering while they work.

Why a short text counts as 200 characters with the hybrid detector: one run of the name model has
a fixed cost, about 0.15 to 0.2 seconds on the laptop this was measured on, whether the text is two
words or a paragraph. A request made of thousands of one-word messages would be far below a plain
character limit and still keep a worker busy for minutes. So each message field, each text part
and each tool call counts as at least 200 characters for every detector run it can cost. The
arguments of one tool call cost one run for all their string values together, plus at most four
single looks. With the default limit that is about 250 detector runs in one request. With the rules
detector there is no such floor: its cost follows the number of characters.

## Settings

A wrong value stops the start with an error that names the variable. Booleans accept `true`,
`false`, `1`, `0`, `yes` and `no`; anything else is an error.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PG_UPSTREAM_URL` | none | Base URL of the answering LLM, `http://` or `https://`. Needed for chat and for the upstream model list. An `http://` URL to a host that is not loopback or private logs a warning at start |
| `PG_UPSTREAM_API_KEY` | none | The LLM's key. Callers never see it |
| `PG_UPSTREAM_API_KEY_FILE` | none | Read that key from a file instead. Setting both is an error |
| `PG_UPSTREAM_MODEL` | none | Send this model name whatever the caller asked for |
| `PG_UPSTREAM_TIMEOUT` | 120 | Seconds, a positive number |
| `PG_API_KEYS` | none | Comma-separated caller keys, at least 16 characters each. A template value such as `replace-with-...` is refused |
| `PG_API_KEYS_FILE` | none | Caller keys from a file, one per line. Lines starting with `#` are ignored. Added to `PG_API_KEYS` |
| `PG_NO_AUTH` | false | Run without caller keys. Ignored when keys are set |
| `PG_DETECTOR` | hybrid | `hybrid` (rules and the model pack) or `rules` (no model; names and addresses are not found reliably) |
| `PG_CHECKER` | false | The optional local checker LLM. Hybrid only |
| `PG_SYSTEM_MESSAGES` | rules | `rules` or `full`, see Messages |
| `PG_HOLD_PROFILE` | letters | `letters` or `chat` |
| `PG_DEFAULT_LANG` | guessed | `en`, `hi`, `hi-Latn`, `de`, `fr` or `es` |
| `PG_ALLOW_HELD` | false | `true` sends held requests anyway (not recommended). A comma-separated list of hold reasons and leftover kinds sends a held request only when every reason is covered, for example `long_digit_run` for texts that carry order numbers |
| `PG_ALLOW_VALUES` | none | Comma-separated literal values that are never masked, such as your own support address |
| `PG_FORWARD_FIELDS` | none | Extra top-level chat fields to forward, see Top-level fields |
| `PG_REMASK_KNOWN` | true | Mask a value that has a placeholder wherever else it appears in the request, see Messages. `false`: only where the detector finds it |
| `PG_KEEP_MAPS` | false | Keep the placeholder map after a chat request |
| `PG_MAX_BODY_BYTES`, `PG_MAX_TEXT_CHARS`, `PG_MAX_CONCURRENCY` | see Limits | Whole numbers of 1 or more |
| `PG_VAULT_PATH`, `PG_VAULT_KEY` | none | Keep placeholder maps in an encrypted file. The key is 64 hex characters; `PG_VAULT_KEY_FILE` reads it from a file. Without a path the maps live in memory and are gone when the process ends |
| `PG_VAULT_TTL_SECONDS` | 86400 | How long a kept map lives, in seconds, 1 or more |
| `PG_VAULT_MAX_ENTRIES` | 100000 | The most placeholder maps kept at once. Beyond it: 503 `vault_full` |

The vault settings also accept their older names without the `PG_` prefix (`VAULT_PATH`,
`VAULT_KEY`, `VAULT_TTL_SECONDS`, `VAULT_MAX_ENTRIES`); the `PG_` name wins.

`privacy_gateway.server.serve(host, port, ssl_certfile=..., ssl_keyfile=...)` serves HTTPS itself
when both files are given. Otherwise put the service behind your own TLS termination, or keep it on
the loopback interface next to its caller.

## What the service logs

The web server's access log: method, path and status.

One line at INFO for every step the gateway takes (`redacted`, `held`, `blocked`, `restored`,
`forgotten`), from the logger `privacy_gateway`:

```
INFO:     privacy_gateway: redacted request_id=3f9c2a71d05b8e44.91ed7eb2-6a0e-4f0c-9d0b-0c9a4c1f6b11 counts=EMAIL:1,PAN:1 hold_reasons=- leftovers=- duration_ms=99.6
```

A line holds the kind of step, the request id with the owner name in front (see Authentication),
how many details of each type were masked or restored, the names of hold reasons and leftover
kinds, and the time taken. It never holds text or values. Plan log retention with these lines in
mind: they are metadata about every request. [security.md](security.md) lists what is never logged.

The service also logs the start-up warning about a plain `http://` upstream, and for an unexpected
error the error type and the code location. It does not log request text, reply text, placeholder
maps or keys.
