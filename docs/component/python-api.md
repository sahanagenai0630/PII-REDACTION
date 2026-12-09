# Python API

Everything on this page is importable from `privacy_gateway` unless a module is named. Importing the
package loads no model and makes no network call. All values in the examples are made up.

```python
from privacy_gateway import (
    AsyncGateway,
    AsyncOpenAICompatible,
    ChatReply,
    ConfigError,
    Conversation,
    EgressBlocked,
    EntityType,
    Event,
    Gateway,
    GatewayConfig,
    Held,
    HoldReason,
    Lang,
    LlmError,
    ModelPackConflict,
    ModelPackError,
    ModelUnavailable,
    OpenAICompatible,
    Policy,
    PrivacyGatewayError,
    Redacted,
    RestoreIncomplete,
    Restored,
    Span,
    StreamRestorer,
    UnknownRequest,
    UnsupportedMessage,
    VaultConfigError,
    VaultFull,
    VaultStore,
)
```

The older import paths (`privacy_gateway.aio`, `privacy_gateway.streaming`, `privacy_gateway.llm_client`,
`privacy_gateway.config`) keep working.

## Gateway

```python
Gateway(
    detector="hybrid",
    *,
    model_pack=None,
    checker=False,
    vault=None,
    vault_path=None,
    vault_key=None,
    preload=False,
    policy=None,
    hold_profile="letters",
    default_lang=None,
    vault_ttl=None,
    on_event=None,
)
```

One instance serves a whole process. Make it once and share it.

| Argument | Default | Meaning |
|---|---|---|
| `detector` | `"hybrid"` | `"hybrid"`: rules for IDs plus the name model for names, addresses and dates of birth (system C in the evaluation). Needs the `[ner]` extra and a model pack, and raises `ModelUnavailable` at construction when either is missing; it never drops to rules quietly. `"rules"`: rules only (system A), no model |
| `model_pack` | the installed, active pack | Folder of the pack to load. Process-wide: one model is loaded per process |
| `checker` | `False` | `True` asks a local LLM about uncertain model detections (system D). Hybrid only. See "The checker" below |
| `vault` | `None` | Your own `VaultStore`. Not together with `vault_path`, `vault_key` or `vault_ttl` |
| `vault_path` | `None` | File of the persistent, encrypted SQLite vault. Needs `vault_key` |
| `vault_key` | `None` | 64 hex characters or 32 bytes. Only with `vault_path` |
| `preload` | `False` | `True` loads the model now instead of on the first request |
| `policy` | `None` | A `Policy`. `None` masks everything the detector finds |
| `hold_profile` | `"letters"` | `"letters"` is the evaluated behaviour. `"chat"` holds fewer short prompts; see [chat-profile.md](chat-profile.md) |
| `default_lang` | `None` | Language used when a call gives none: `en`, `hi`, `hi-Latn`, `de`, `fr` or `es`. `None` guesses it from the text |
| `vault_ttl` | 86400 | Seconds a placeholder map is kept by the built-in vault |
| `on_event` | `None` | Called with each `Event`. It runs inside the call, so keep it quick. An exception it raises is logged by type and does not stop the gateway |

A wrong argument raises `ValueError` or `TypeError` at construction. Without vault arguments the vault
is in memory, or the SQLite vault when the vault path and key are set in the environment
(see [configuration.md](configuration.md)).

`Gateway` is a context manager. `close()` releases the SQLite vault file; the in-memory vault needs no
closing.

Attributes: `detector`, `system` (`"A"`, `"C"` or `"D"`), `policy`, `hold_profile`, `default_lang`,
`vault`.

### redact

```python
gw.redact(text, *, lang=None, request_id=None) -> Redacted
```

Masks one text and stores its placeholder map in the vault. A held text is returned, not refused, and
its map is kept, because a reviewer needs both. So check before sending: call `gw.guard(result)` or
`result.raise_if_held()`. Call `forget` when the text will not be used.

`Redacted` fields:

| Field | Meaning |
|---|---|
| `text` | The masked text |
| `request_id` | Key of the placeholder map in the vault. Needed to restore or forget |
| `spans` | What was found: offsets into the original text, type, source, score. A span's repr hides its value |
| `placeholders` | The placeholder of each span, in the same order |
| `held` | True when the gateway is not sure the text is clean |
| `hold_reasons` | Why it is held (names, see [holds-and-errors.md](holds-and-errors.md)) |
| `leftovers` | The kinds the leftover scan saw (names, never values) |
| `lang` | The language used for detection |
| `duration_ms` | Time spent masking |

`raise_if_held()` raises `Held` for a held result and returns the result otherwise.

### guard

```python
gw.guard(text_or_redacted, *, allow_held=False) -> None
```

The last check before text leaves. It raises, or returns `None` when the text may go.

- Given a `Redacted`: raises `Held` when the text is held (unless `allow_held` covers its reasons),
  then checks the masked text for visible IDs and raises `EgressBlocked` if one is found.
- Given a plain `str`: it can only do the second part.

The check looks for structured IDs: PAN, Aadhaar, cards, IBAN, email, phone numbers, the German,
French and Spanish IDs, UPI, IFSC and the United States IDs. It does not look for names or addresses.
With a policy, the types and values the policy left visible are not counted.

### restore

```python
gw.restore(request_id, text, *, strict=False) -> Restored
```

Puts the real values back into text that carries this request's placeholders. It accepts the forms an
LLM tends to write: `[NAME_1]`, `NAME_1`, `[name 1]`, `[ NAME-1 ]`. It never guesses.

`Restored` fields: `text`, `restored`, `unrestored` (in the map, absent from the text: normal),
`invented` (placeholder-shaped, not in the map: left as written), `ambiguous` (no number, such as
`[NAME]`: left as written), `leftover` (half a placeholder such as `[NAME_1`), and the property
`complete` (true when `invented`, `ambiguous` and `leftover` are all empty). The repr leaves out `text`.

`strict=True` raises `RestoreIncomplete` instead of returning an incomplete result. `UnknownRequest`
is raised when the map is unknown, forgotten or expired.

### restore_json

```python
gw.restore_json(request_id, raw) -> str
```

Restores inside JSON held in a string, such as the tool-call arguments in an LLM reply. String values
and keys are restored and the result is serialised again, so it stays valid JSON when a real value
contains a quote or a line break. Text that is not valid JSON is restored as plain text. A number that
was masked comes back as a string.

### forget

```python
gw.forget(request_id) -> None
```

Deletes this request's placeholder map now, without waiting for it to expire.

### chat

```python
gw.chat(messages, llm, *, lang=None, allow_held=False, system_messages="rules", keep_map=False,
        remask_known=True) -> ChatReply
```

Masks every message, checks them, calls `llm` with the masked messages and restores the reply.

- `messages` is a list of chat-completions message dicts. One numbering is shared by the whole
  conversation, so `[NAME_1]` is the same person in every message.
- `llm` is an `OpenAICompatible` or any callable that takes the message list and returns text.
- Each outgoing message is rebuilt from the fields that can be checked: role, content, tool calls,
  names and ids. Images, audio, files and unknown fields with a value raise `UnsupportedMessage`;
  nothing is sent. An unknown field that carries nothing (`"annotations": []`, `"audio": null`) is
  left out, so an assistant message a provider returned can be sent back as history.
- The string values of one tool call's arguments are masked together, each read with its key in
  front; up to four short values the joint run found nothing in are read once more on their own.
- `allow_held`: `False` (default) raises `Held` for a held conversation and sends nothing. `True`
  sends it anyway. A set of hold reason names and leftover kinds, such as `{"long_digit_run"}`, sends
  it only when every reason is covered.
- `system_messages="rules"` (default): messages with role `system` or `developer` are your own
  instructions, so only IDs are masked in them and the name model is not run. Pass `"full"` if you
  put customer text there.
- `keep_map=False` (default): the placeholder map is deleted as soon as the reply is restored, and
  also when the request is held or blocked or the LLM fails. `keep_map=True` keeps it after a
  successful call, for restoring later texts with `reply.request_id`; you then `forget` it yourself.
- `remask_known=True` (default): a value that got a placeholder in one message is masked in every
  other message too, also where the detector missed it, and so is one word of a longer name when it
  is written with a capital inside a sentence. At the start of a sentence a capital is no sign of a
  name, so `Mark this as urgent` after `Mark Stone` is left alone. The step can still replace an
  ordinary capitalised word that is part of a masked name (`the Stone bridge`). `False` masks only
  what the detector finds in each message.

`ChatReply` fields: `text` (the restored reply), `request_id` (a correlation id; the map behind it is
already gone unless `keep_map=True`), `sent` (exactly what the LLM received), `raw_reply` (the reply
before restoring), `restored` (the full `Restored`), and the property `complete`.

### conversation

```python
conv = gw.conversation(lang=None, remask_known=True)
masked = [conv.mask(t) for t in texts]
request_id = conv.commit()  # raises Held or EgressBlocked; nothing may be sent then
gw.restore(request_id, reply)
```

`Conversation` masks several texts that go to the LLM together and stores one placeholder map for all
of them. Use it for prompt shapes `chat` does not cover: retrieved documents, several prompts in one
batch.

| Member | Meaning |
|---|---|
| `mask(text, *, rules_only=False)` | Masks one text. `rules_only=True` is for instructions you wrote yourself: IDs are masked, the name model is not run |
| `finds(text, *, rules_only=True)` | True when a detector finds a private detail in `text`. Nothing is masked or remembered |
| `commit(*, allow_held=False, keep_held_map=False)` | Runs the hold and outgoing checks, stores the map and returns its request id. Raises `Held` or `EgressBlocked`; the map is then not stored. `keep_held_map=True` stores it for a held conversation so a reviewer can restore; `Held.request_id` is then its id and you must `forget` it |
| `mask_many(texts, *, rules_only=False, labels=None, singles=0)` | Masks several short texts with one detector run and returns them in order. `labels` gives each text a short label that is read in front of it (`customer name: ...`) and never returned; `singles` is how many short texts in which the joint run found nothing get a run of their own. `mask_json_text` uses it for tool arguments |
| `remask_known` | Default `True`: a value that already has a placeholder is masked wherever else it appears as a whole word, also where the detector missed it. One word of a multi-word name is masked too when it is written with a capital inside a sentence, not at the start of one |
| `hold_reasons`, `leftovers`, `count`, `counts` | What was collected so far |

Nothing is stored in the vault until `commit` succeeds. A conversation is used by one thread, for one
request.

For chat messages and tool arguments outside `chat`, `privacy_gateway.messages` has `mask_message`,
`mask_json_text`, `restore_json_text` and `guard_payload`.

## Policy

```python
import re
from privacy_gateway import EntityType, Gateway, Policy

policy = Policy(
    mask=None,  # None: every type. Or a set of EntityType to mask
    allow=("support@bank.example",),  # values that are not private here
    deny=((re.compile(r"\bPRJ-[A-Z]{4}\b"), EntityType.CLAIM_NO),),  # always masked, as that type
    extra_detectors=(),  # your own detector(text, lang) -> list[Span]
)
gw = Gateway("rules", policy=policy)
gw.redact("Write to support@bank.example or priya.nair@example.com about PRJ-ABCD.").text
# "Write to support@bank.example or [EMAIL_1] about [CLAIM_1]."
```

| Field | Meaning |
|---|---|
| `mask` | The entity types to mask. A detection of any other type is left visible. `None` means all |
| `allow` | Strings (matched against a detected value, ignoring case) or compiled patterns (must match the whole value) |
| `deny` | `(value or pattern, EntityType)` pairs that are always masked as that type |
| `extra_detectors` | Callables `detector(text, lang)` returning `Span`s with offsets into `text`. A span that overlaps one the gateway already has is dropped. A span whose offsets do not match the text raises `ValueError` |

Leaving something visible is your decision. The hold logic and the outgoing check stop looking at
exactly those types and values, and still look at everything else. A policy is frozen once made.

## Event

Every step emits an `Event` to `on_event` and to the `privacy_gateway` logger at INFO. The package
attaches no log handler of its own; attach one to see events.

| Field | Meaning |
|---|---|
| `kind` | `redacted`, `held`, `blocked`, `restored` or `forgotten` |
| `request_id` | The placeholder map it concerns, or `""` |
| `counts` | `redacted` and `held`: details masked per entity type. `blocked`: the ID types still visible. `restored`: how many placeholders were restored, invented, ambiguous, leftover |
| `hold_reasons`, `leftovers` | Names only |
| `duration_ms` | Time spent in the step |

An event never carries text or values.

## VaultStore

A protocol with three methods. Pass an object that has them as `vault=`.

```python
def put(self, mapping: dict[str, str], request_id: str | None = None) -> str: ...
def get(self, request_id: str) -> dict[str, str] | None: ...
def delete(self, request_id: str) -> None: ...
```

`put` stores a map and returns its request id. `get` returns the map, or `None` when it is unknown or
expired. The built-in vaults encrypt with AES-256-GCM. A store of your own must protect the maps
itself: they hold the real values. The built-in stores raise `VaultFull`
(`privacy_gateway.engine.vault`) when they already hold the maximum number of live maps.

## StreamRestorer

```python
from privacy_gateway.streaming import StreamRestorer

restorer = StreamRestorer(gw, request_id, max_pending=64)
for chunk in llm_stream:  # masked text from the LLM
    text = restorer.feed(chunk)
    if text:
        send_to_user(text)
send_to_user(restorer.flush())
```

Restores a reply that arrives in chunks. A placeholder split across chunks (`"[EM"` then `"AIL_1]"`)
is held back until it is whole. Ordinary text is delayed by at most the word being written. Feeding a
reply in any chunking gives the same text as restoring it whole. `restored`, `invented` and `ambiguous`
list what has been seen so far. One restorer serves one reply and is not shared between threads. The
map must still exist, so use it with `redact`, `Conversation.commit` or `chat(keep_map=True)`.

The restorer only puts values back. It does not check the text.

## AsyncGateway

```python
from privacy_gateway.aio import AsyncGateway

agw = AsyncGateway(Gateway("rules"))
masked = await agw.redact("PAN ABCPN1234F")
reply = await agw.chat(messages, llm)  # llm may be a normal or an async callable
```

Wraps one `Gateway` and runs each step in a worker thread, so masking does not stop the event loop.
Methods: `redact`, `restore`, `guard`, `forget`, `chat`, and the property `gateway`. Each takes the
same arguments as the method it wraps, including `restore(..., strict=True)` and
`guard(..., allow_held=...)`. It adds no logic:
the checks, holds and errors are those of the synchronous API. Worker threads come from the event
loop's default executor.

## OpenAICompatible and AsyncOpenAICompatible

```python
OpenAICompatible(base_url, model, *, api_key=None, api_key_env=None, timeout=60.0,
                 headers=None, params=None, client=None)
```

A blocking client for one chat-completions endpoint. Call it with the messages; it returns the reply
text. `base_url` is the API root including the version, such as `https://llm.example/v1`.
`api_key_env` names the environment variable that holds the key; a variable that is not set raises
`ValueError` at construction. `params` adds body fields such as `{"temperature": 0}`. `client` is your
own `httpx.Client` for proxies or certificates. Use it as a context manager or call `close()`.

`AsyncOpenAICompatible` (`privacy_gateway.llm_client`) is the same for asyncio code, with
`await llm(messages)`, `aclose()` and `async with`. Use it with `AsyncGateway.chat`.

Both raise `LlmError`, which never carries the prompt, the reply or the key. Requests are not streamed.

## The LangChain wrapper

```python
from privacy_gateway.integrations.langchain import protect

safe_model = protect(chat_model, Gateway())
text = safe_model.invoke([("user", "...")])
```

Needs `langchain-core` (the `[langchain]` extra). It is one `Gateway.chat` call around the wrapped
model. Tool calls and tool results are refused with `TypeError`. The reply is returned whole, as text.
LangChain tracers attached to the outer chain see the original text and the restored reply, so do not
send those traces outside your network. This wrapper has unit tests only.

## Exceptions

Every error the package raises on purpose is also a `PrivacyGatewayError`, so one `except` clause
covers a held text, a blocked text, an unsupported message, an LLM failure and a vault or pack
problem. Each keeps the built-in base it had before, listed below, so older `except` clauses keep
working. A wrong argument still raises a plain `ValueError` or `TypeError`.

```python
from privacy_gateway import Gateway, Held, PrivacyGatewayError

try:
    reply = gw.chat(messages, llm)
except Held as held:
    review(held.reasons)  # reason names, never the text
except PrivacyGatewayError:
    fail_the_request()  # nothing was sent, or nothing usable came back
```

| Exception | Base (besides `PrivacyGatewayError`) | Raised when | Carries |
|---|---|---|---|
| `Held` | `RuntimeError` | A held text was about to be sent: `guard(redacted)`, `raise_if_held`, `chat`, `Conversation.commit` | `reasons`, `leftovers`, `request_id` (`""` when no map was kept) |
| `EgressBlocked` | `Exception` | An ID is still visible in outgoing text | `types` |
| `UnsupportedMessage` | `TypeError` | A chat message cannot be checked | `code`: `bad_request` or `unsupported_content` |
| `UnknownRequest` | `KeyError` | No placeholder map for this request id | |
| `RestoreIncomplete` | `RuntimeError` | `restore(strict=True)` found placeholders it could not put back | `invented`, `ambiguous`, `leftover` |
| `ModelUnavailable` | `RuntimeError` | The hybrid detector has no usable model | |
| `ModelPackConflict` | `ModelUnavailable` | A second, different model pack was asked for while one is loaded | |
| `ModelPackError` | `RuntimeError` | A model pack is missing, incomplete, does not match its manifest or its pin | |
| `VaultConfigError` | `RuntimeError` | The vault cannot start safely, for example a path without a key | |
| `VaultFull` | `RuntimeError` | The vault holds its maximum of live maps | |
| `LlmError` | `RuntimeError` | The answering LLM did not return a usable reply | |
| `ConfigError` | `RuntimeError` | A setting read from the environment is wrong | |
| `ValueError`, `TypeError` (not a `PrivacyGatewayError`) | | A wrong argument | |

No exception message contains request text, reply text or a detected value. They carry type names,
reason names and counts.

## The checker

`checker=True` sends each uncertain model detection, with about 200 characters of context on each
side, to a local LLM through the Ollama API. The checker can only unmask. A timeout, an invalid answer
or a checker that is down keeps the mask.

The checker is sent original text, so it must run inside your network. The endpoint's host is checked
before any call. A host that is not loopback or a private address is refused, and a refused checker
behaves like one that is down. `PG_CHECKER_ALLOW_REMOTE=true` overrides this for an endpoint you run
yourself behind a public-looking name.

On the sealed test split the checker (system D) held fewer letters and let more values through than
the hybrid alone: 65 against 51. It is off by default.

## Thread safety

- `Gateway` methods are safe to call from several threads.
- A `Conversation` and a `StreamRestorer` belong to one thread and one request.
- The SQLite vault can be shared by threads of one process. Sharing one vault file between several
  processes is untested.

## One model pack per process

The name model is loaded once per process. `model_pack` and the pack variable are process-wide.
Asking for a second, different pack while a model is loaded raises `ModelPackConflict`; it is not a
silent switch. To use another pack, start another process. The first hybrid call loads the model; `preload=True` moves that
cost to start-up.
