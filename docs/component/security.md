# Security of the component

This is the threat model for the packaged component: the library, the HTTP service and the model
packs. The threat model of the original proof of concept, with its roles, review queue and audit
table, is in [../security.md](../security.md) in the source repository. How to report a problem: [../../SECURITY.md](../../SECURITY.md).

Nothing here has been reviewed by an outside party. No penetration test has been done.

## What the component protects, and from whom

The component reduces the private details that reach an LLM. The party it protects against is the
LLM provider and anything on the path to it. It does not protect against someone who holds the vault
and its key, the caller key, or a shell on the host.

| Asset | Where it lives | Protection |
|---|---|---|
| Original text | In memory while a request is handled. Never written to disk by the component | Not logged, not in errors, not in events |
| Placeholder maps (placeholder to real value) | The vault: memory, or an SQLite file | AES-256-GCM per request, expiry, deletion on `forget` |
| Vault key | Your environment, a key file, or your secret store | Never logged or printed. Not stored by the component |
| Caller keys, upstream key | Environment or key files | Compared in constant time. Never forwarded to the LLM (caller keys) or to callers (upstream key) |
| Model pack | A folder on disk | SHA-256 of every file checked against the manifest; optional pinned manifest digest |

## What is encrypted

- Each placeholder map is encrypted with AES-256-GCM under the vault key, with a fresh 12-byte nonce.
- The request id is the associated data. A row copied under another request id does not decrypt.
- This applies to the in-memory vault too, so a memory dump of the store shows no plain values.
- The SQLite file is created owner-only (mode 0600) on POSIX. Plaintext values are never written to it.
  On Windows the mode is ignored; that behaviour is untested.
- Not encrypted by the component: the text in flight between your application and the service, and
  between the service and the LLM. Use TLS (see below).

Tests: `tests/security/test_vault_at_rest.py`, `tests/unit/test_vault.py`.

## Key handling

- The vault key is 64 hex characters (256 bits). It is read from `PG_VAULT_KEY`, from the file named
  by `PG_VAULT_KEY_FILE`, or passed as `vault_key`.
- A vault file without a key is refused. The component does not invent a key for a file vault,
  because the stored maps would be unreadable after a restart.
- Without a file vault, a random key is made per process. It is gone when the process ends, and so
  are the maps.
- `privacy-gateway init --env-file PATH` writes a new caller key and vault key to a new file with
  mode 0600. It never overwrites a file.
- Error messages name the variable. They never show a key or the contents of a key file.
- Not provided: key rotation, a KMS or HSM integration, envelope encryption. To rotate the vault key
  today, start with a new key and a new vault file once the old maps have expired.

## How long maps are kept

| Path | When the map is deleted |
|---|---|
| `Gateway.chat` | As soon as the reply is restored, and on every failure. `keep_map=True` keeps it |
| A held or blocked `chat` or `Conversation.commit` | Never stored. `keep_held_map=True` stores it for review |
| `Gateway.redact` (manual path) | When you call `forget`, or at expiry. A held text keeps its map so a reviewer can restore |
| HTTP `/v1/chat/completions` | As soon as the reply is restored, and on every failure. `PG_KEEP_MAPS=true` keeps it |
| HTTP `/v1/redact` | On `/v1/forget`, `DELETE /v1/requests/{id}`, or at expiry |

Expiry is 24 hours by default (`PG_VAULT_TTL_SECONDS`, `vault_ttl`). The vault holds at most 100,000
live maps by default (`PG_VAULT_MAX_ENTRIES`). When it is full, a new request fails closed; it is not
sent without a map.

Reversible placeholders are personal data for as long as the map exists. Deleting the map is what
makes the masked text no longer reversible by this component.

## Request ids and callers (service)

- A placeholder map belongs to the caller key that created it. Another key gets 404
  `unknown_request` for the same request id, exactly as if the id did not exist.
- The owner is a short digest of the key, never the key.
- With `PG_NO_AUTH=true` all callers share one owner. The service refuses to start without caller
  keys unless that variable is set on purpose, because `/v1/restore` returns real values.
- In the library there are no callers: whoever holds the `Gateway` object and a request id can
  restore. Scope request ids in your own code.

Tests: `tests/unit/test_server.py`, `tests/unit/test_server_hardening.py`.

## What is never logged

- Request text, reply text, detected values, placeholder maps and keys are never logged, and no
  error message or event contains them.
- Events and log lines carry: the event kind, the request id, counts per entity type, hold reason
  names, leftover kinds and timings.
- A caller-chosen request id that is not a plain token is not written to the log.
- The service adds the web server's access log: method, path, status.
- Span objects hide their value in `repr`. `Restored` and `ChatReply` leave their text out of `repr`.

Your own code can still log what it receives: `Restored.text` and `ChatReply.text` hold real values.

Tests: `tests/unit/test_events.py`, `tests/unit/test_gateway_safety.py`.

## The checker sees original text

The optional checker LLM (`checker=True`, `PG_CHECKER=true`) is sent the candidate and about 200
characters of original text on each side. So it must run inside your network.

- Before any call, the host of the checker URL is checked. Loopback and private addresses are
  accepted. Anything else is refused, and a refused checker behaves like one that is down: the detail
  stays masked.
- `PG_CHECKER_ALLOW_REMOTE=true` accepts a host that does not look local. Set it only for an endpoint
  you run yourself.
- The checker can only unmask a detection. It cannot add one. On the sealed test split it let more
  values through than the hybrid alone (65 against 51), because it holds fewer letters.
- Verdicts are cached by a salted hash of the excerpt, never by the excerpt.

Test: `tests/unit/test_checker_locality.py`.

## No network calls of its own

The library makes two kinds of network call, both configured by you: to the answering LLM (only from
`chat` with an `OpenAICompatible`, or from the service to `PG_UPSTREAM_URL`) and to the checker when it
is on. Nothing else: no update check, no usage reporting, no model download.

- The ONNX Runtime library contains a usage-telemetry client. The package sets
  `ORT_DISABLE_TELEMETRY=1` before ONNX Runtime is imported, and the container images set it too. A
  value you set yourself is kept.
- How to check it: `scripts/check_no_egress.sh [pack folder]` runs one hybrid redact under `strace`
  and fails if the process connects, or sends a datagram, to any address that is not loopback.
  When `strace` or the pack is missing it prints `SKIPPED` and exits 0: nothing was watched, so that
  is not a pass. With `--require` a skipped check exits 77. `make check-egress` uses `--require`.
  `tests/security/test_no_native_egress.py` checks in every test run that the variable is set, and runs
  the `strace` check when `RUN_EGRESS_TEST=1` is set.
- Result of the last run: on 7 December 2026, on one Linux x86-64 machine (Ubuntu 26.04, Python
  3.11.15, onnxruntime 1.32.0, the fp16 model pack 1.0.0), `scripts/check_no_egress.sh` reported
  `connect() calls: 0 in total, 0 to an IP address, 0 not loopback`, and the `strace` test passed with
  `RUN_EGRESS_TEST=1`. On 9 December 2026 the script was extended to watch `sendto`, `sendmsg` and
  `sendmmsg` as well; on the same machine it reported
  `connect and send calls: 0 in total, 0 naming an IP address, 0 not loopback`. This covers one hybrid redact in one process. It was not run on macOS or
  Windows (untested), and it does not cover the service's call to the answering LLM, which is a
  connection you configure.
- `tests/security/test_no_egress.py` traps Python sockets during the redacted path. A Python-level
  trap does not see native code, which is why the `strace` check exists.
- Model packs are installed from a file. The component never downloads a model.

For the service in a container, give it no outbound route except to the LLM. See
[container.md](container.md).

## Model packs: integrity is not origin

- A pack carries a manifest with the SHA-256 of `model.onnx` and `tokenizer.json`. Every file is
  checked against it when the pack is installed and when it is loaded.
- That proves the files are the ones the manifest was written for: no corruption, no partial copy.
  It does not prove who made the pack, because the manifest travels with the files.
- To pin one exact pack, get the manifest digest through a separate channel and set
  `PG_MODEL_PACK_SHA256`, or pass `--sha256` to `privacy-gateway pack install`. A pack with any other
  manifest is then refused.
- Packs are not signed. A release carries a `SHA256SUMS` file; where it is published and whether it
  is signed is an open decision ([../product/open_decisions.md](../product/open_decisions.md)).
- Installing is built for untrusted archives: only known file names are extracted, paths inside the
  archive are never used, and sizes are capped.

See [model-packs.md](model-packs.md). Tests: `tests/unit/test_packs.py`.

## Transport

- `privacy-gateway serve` listens on 127.0.0.1 by default, without TLS.
- Off loopback, TLS must be terminated in front of the service, or the service started with
  `--ssl-certfile` and `--ssl-keyfile`. Caller keys and original text travel in the request.
- An `http://` upstream URL to a host that is not loopback or private logs a warning at start. Masked
  text is still customer text.
- Every response carries `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

## Service hardening that exists

- Unknown message fields, unknown top-level fields, images, audio and files are refused, not passed on.
- `user`, `metadata`, `store`, `safety_identifier` and `prompt_cache_key` are dropped and never
  forwarded.
- Limits on body size, text size and concurrent requests ([configuration.md](configuration.md)).
- `/health` without a key returns only the status.
- `/docs` and `/openapi.json` are not served.
- A wrong setting stops the start and names the variable.

## What is not provided

- Single sign-on, users or roles. The service knows caller keys only.
- A KMS or HSM integration, and key rotation.
- High availability, clustering, or a shared vault for several instances. Each process has its own
  in-memory vault; sharing one SQLite file between processes is untested.
- Rate limiting per caller. There is one concurrency limit for the whole service.
- An audit log of who restored what. Events can feed one that you build.
- A review screen for held texts.
- Signed packages, signed model packs or a software bill of materials. `THIRD_PARTY_LICENSES.md` lists
  the dependencies and their licences.
- A penetration test, an independent audit, or any certification or compliance statement.
- A guarantee that every private detail is found. See [limits.md](limits.md).
