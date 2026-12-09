# Security

Privacy Gateway handles personal data on its way to an LLM. This page says how to report a
problem, what counts as one, how the component is built to fail, and what it does not offer.

Status: version 0.1.0, pre-1.0. It came out of a proof of concept and has been evaluated on synthetic
data only. No production use is claimed.

## Reporting a problem

Report a suspected vulnerability privately, through the private channel named by the owner of this
repository. That channel has not been published yet: naming it is an owner decision, and this file
will carry it once it is made. Until then, contact the person or team that gave you the package.

Please do not open a public issue for a suspected vulnerability, and do not put real personal data
in any report. A made-up example that shows the same behaviour is enough, and it is what the tests
in this repository use.

A useful report has: the version (`privacy-gateway --version`), the detector (`rules` or `hybrid`)
and the model pack name, how it was run (library, service, container), a synthetic input that
shows the problem, and what you expected.

No response time is promised. There is no bug bounty.

## What is in scope

- A private detail that the documentation says is found, and that reaches the LLM unmasked without
  the request being held or blocked.
- A way to read another caller's placeholder map or restored text through the HTTP service.
- Request text, reply text or real values appearing in logs, events, error messages or metrics.
- A way to make the service forward content it has not masked or checked (an unknown field, a file,
  an image, an oversized body).
- Weaknesses in how the vault encrypts or expires placeholder maps.
- A model pack that is accepted although its files do not match the manifest.
- The package or the container image making a network call other than to the configured answering
  LLM and the optional checker LLM.

## What is not a vulnerability here

- A name, address or other detail that the detector misses, when the request was held or the type
  is documented as not covered. Detection is statistical for names and addresses and is not
  complete; `docs/component/limits.md` lists what is known. Missed detections are still worth
  reporting as ordinary issues, with synthetic examples.
- Anything that needs the vault key, the caller key or shell access to the host. Whoever holds the
  vault file and its key can read the real values: that is how restoring works.
- What the answering LLM does with the masked text. The component does not control it.
- The proof-of-concept code around the component (`api/`, `app/`, `ui/`, `eval/`, `datagen/`). It
  is a demonstrator and is not part of the package.

## How it fails

The component is built to stop when it is unsure, not to send:

- A text the hold logic is unsure about is marked held. `Gateway.chat`, `Conversation.commit`,
  `Gateway.guard(redacted)` and the HTTP service refuse to send it unless the caller allows that
  on purpose.
- Before text leaves, the outgoing check looks at it again. An identifier that is still visible
  stops the request (`EgressBlocked`, HTTP 422).
- Content that cannot be checked is refused, not passed through: images, audio, files, and message
  or request fields the service does not know.
- The hybrid detector refuses to start without a model pack. It does not drop to rules quietly.
- A model pack is checked against the SHA-256 values in its manifest before it is used.
- A wrong setting stops the service at start and names the variable. It is not replaced by a default.
- The service refuses to start without caller keys unless `PG_NO_AUTH=true` is set on purpose.
- A placeholder the reply invents, or one without a number, is left as written. It is never guessed.
- If the optional checker LLM does not answer, the detail stays masked.
- Logs and events carry counts, reason names and timings. They do not carry text or values.

These behaviours are covered by unit tests in `tests/`. They have not been reviewed by an outside
party.

## What is not provided

- No certification and no compliance statement of any kind. Using the component does not by itself
  make a system meet any law or standard.
- No penetration test and no independent security audit have been done.
- No bug bounty.
- No guarantee that every private detail is found. The measured results, on synthetic letters, are
  in `docs/results/` and `docs/findings.md`.
- No signed releases yet. A release carries a `SHA256SUMS` file; where it is published and whether
  it is signed are owner decisions.
- No security support for the proof-of-concept code outside `privacy_gateway/`.

## Handling the vault

Reversible placeholders are still personal data. Keep the vault key in a secret store, away from
the vault file and its backups. Rotate caller keys and the upstream key through the environment or
key files; none of them is stored by the component.

## Dependencies

`make audit` runs `pip-audit` on exactly what the component installs (the wheel with the `ner` and
`server` extras, at the versions in `uv.lock`). CI runs the same check.
