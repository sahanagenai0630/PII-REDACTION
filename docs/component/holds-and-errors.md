# Holds and errors

The component stops when it is unsure. A text it is unsure about is held: it is masked, but it should
not go to an LLM until a person has looked or the caller has decided to accept the reason. This page
lists why a text is held, what to do about it, and the errors the Python API raises. The HTTP error
table is in [http-api.md](http-api.md#errors); the CLI exit codes are in [cli.md](cli.md#exit-codes).

## Where a hold stops a request

| Path | What happens to a held text |
|---|---|
| `Gateway.redact` | Returned with `held=True`. Nothing is refused yet: you must check |
| `Gateway.guard(redacted)` or `redacted.raise_if_held()` | Raises `Held` |
| `Gateway.chat`, `Conversation.commit` | Raises `Held`. Nothing is sent and no placeholder map is kept |
| HTTP `/v1/chat/completions` | 422 with code `held`. Nothing is sent |
| HTTP `/v1/redact` | 200 with `"held": true`. You must check the flag |
| CLI `redact` | Exit code 3 |

Holding never changes what was masked. It only decides whether the masked text may leave.

## The four hold reasons

| Reason | What it means | Detector |
|---|---|---|
| `uncertain_band` | The name model scored at least one detection in its uncertain band. The detail is masked, but the model was not sure, so it may also have missed a similar one | hybrid only |
| `leftover_scan` | After masking, something that still looks private is visible. `leftovers` names the kind | both |
| `hinglish_low_confidence` | The text is Hinglish (romanised Hindi) and either no name was found or the model found one with low confidence. Names in Hinglish are the model's weak spot | both |
| `unvalidated_shape_no_cue` | A number shaped like an Aadhaar or a card number failed its checksum and has no cue word nearby. The rules left it visible, because it is usually an order or transaction number | both |

## The leftover kinds

| Kind | What the scan saw in the masked text | Belongs to reason |
|---|---|---|
| `pan_shape` | Five letters, four digits and a letter | `leftover_scan` |
| `long_digit_run` | A run of eight or more digits (spaces and hyphens inside it are allowed) | `leftover_scan` |
| `email_or_upi_like` | A character, an `@`, a character | `leftover_scan` |
| `title_then_capitalised_word` | A title such as Mr, Shri, Herr or Mme followed by a capitalised word | `leftover_scan` |
| `aadhaar_shape_checksum_failed` | Twelve digits that fail the Verhoeff checksum | `unvalidated_shape_no_cue` |
| `card_shape_checksum_failed` | Thirteen to nineteen digits that fail the Luhn checksum | `unvalidated_shape_no_cue` |

Reasons and kinds are names. They never contain the value that was seen.

## What a reviewer should do

The reviewer needs the masked text and, to see what is behind a placeholder, the placeholder map.
`Gateway.redact` keeps the map for a held text; `Conversation.commit(keep_held_map=True)` keeps it for
a held conversation. The component has no review screen: you build that step, or route held texts to
an existing queue.

| Reason or kind | Look for | Then |
|---|---|---|
| `uncertain_band` | Names, addresses or dates of birth still readable in the masked text | If one is visible, mask it by hand or reject the text. If none is, send it |
| `long_digit_run` | Is the number an order, ticket or transaction number, or an account, phone or ID number? | Business number: send. Personal number: mask it by hand or reject |
| `pan_shape` | Is the ten-character code a PAN? | If yes or unsure, mask or reject |
| `email_or_upi_like` | An address or UPI ID the rules did not accept (a typo, an unusual handle) | Mask or reject |
| `title_then_capitalised_word` | A name after a title that the detector missed | Mask or reject |
| `aadhaar_shape_checksum_failed`, `card_shape_checksum_failed` | A mistyped Aadhaar or card number, or an order number | Mistyped ID: mask or reject. Order number: send |
| `hinglish_low_confidence` | Any name in the text | Mask what was missed, or reject |

After the decision, call `forget` for a text that will not be sent, so its map does not wait for expiry.

On the sealed test split, 45% of synthetic letters were held under the hybrid detector. The synthetic
letters contain look-alike numbers on purpose; the share on real traffic is unknown.

## The hold profiles

| Profile | For | Difference |
|---|---|---|
| `letters` (default) | Letters and long documents. This is the evaluated behaviour | Every rule above applies as written |
| `chat` (opt-in) | Short chat and agent prompts | The leftover scan skips two kinds of digit run: a valid ISO date or timestamp with no birth cue before it (`2026-12-07 14:30:00`), and digits glued by a hyphen to a neutral letter prefix (`ORD-20260412`). The language guess is stricter, and the hybrid detector drops a few known model false alarms. It never holds a text that `letters` lets through |

Set it with `Gateway(hold_profile="chat")` or `PG_HOLD_PROFILE=chat`. The `chat` profile was not part of
the sealed test run. It was measured on 60 made-up prompts: with the hybrid detector, 15 of 40 clean
prompts were held under `letters` and 4 of 40 under `chat`. The full table and what you give up are in
[chat-profile.md](chat-profile.md).

## Allowing chosen reasons

Sending a held text is the caller's decision. Three levels exist:

- `allow_held=False` (default): a held text is never sent.
- `allow_held={"long_digit_run"}`: a held text is sent only when every one of its reasons is covered.
  A reason is covered by its own name. `leftover_scan` and `unvalidated_shape_no_cue` are also covered
  when every leftover kind behind them is named. So `{"long_digit_run"}` lets a text with an order
  number through and still stops one that also shows an email-like string.
- `allow_held=True`: every held text is sent. Not recommended.

`allow_held` is an argument of `Gateway.chat`, `Gateway.guard` and `Conversation.commit`. The service
reads it from `PG_ALLOW_HELD` (`false`, `true`, or a comma-separated list). `uncertain_band` and
`hinglish_low_confidence` can only be allowed by name.

## The outgoing check

Separate from the hold. Before text leaves, the rules look at it once more. If a structured ID is
still visible the request stops: `EgressBlocked` in Python, 422 `egress_blocked` over HTTP, exit code 4
in the CLI. `types` names the ID types. The check does not look for names or addresses.
`allow_held` does not override it. A `Policy` does: types it does not mask and values on its allow
list are not counted.

## Python exceptions

Every exception in this table is also a `PrivacyGatewayError`, so `except PrivacyGatewayError` catches
all of them. Each keeps the built-in base it had before (`RuntimeError`, `KeyError`, `TypeError`).

| Exception | Meaning | What to do |
|---|---|---|
| `Held` | The text is held. `reasons`, `leftovers`, `request_id` | Do not send. Review, rewrite, or allow the reason on purpose |
| `EgressBlocked` | An ID is visible in outgoing text. `types` | Do not send. The text was not masked, or an ID was added after masking |
| `UnsupportedMessage` (a `TypeError`) | A chat message has a part that cannot be checked: an image, audio, a file, an unknown field. `code` is `bad_request` or `unsupported_content` | Remove the part, or mask that content yourself with a `Conversation` |
| `UnknownRequest` (a `KeyError`) | No placeholder map for this request id: never stored here, forgotten, or expired | Nothing can be restored. Check `keep_map`, the vault settings and the expiry |
| `RestoreIncomplete` | `restore(strict=True)` found invented, ambiguous or cut-off placeholders | Do not show the text as final. Ask the LLM again or handle the listed pieces |
| `ModelUnavailable` | The hybrid detector has no model pack or no runtime | Install the `[ner]` extra and a pack, or choose `Gateway("rules")` on purpose |
| `ModelPackConflict` (a `ModelUnavailable`) | A second, different model pack was asked for while one is loaded | Use one pack per process |
| `ModelPackError` | The pack is missing a file, does not match its manifest, or does not match the pinned digest | Reinstall the pack from a trusted copy |
| `VaultConfigError` | A vault path without a key, or a key that is not 64 hex characters | Fix the setting. A throwaway key is never invented for a file vault |
| `VaultFull` | The vault holds its maximum of live maps | `forget` finished requests, wait for expiry, or raise the cap |
| `LlmError` | The answering LLM was unreachable, answered an error status, or replied in the wrong shape | Retry or report. The message holds no prompt or reply text |
| `ConfigError` | A setting in the environment is wrong. The message names the variable | Fix the variable. It is never replaced by a default |

`chat` deletes the placeholder map when any of these stops the call.
