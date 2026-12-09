# Changelog

All notable changes to the `privacy-gateway` package are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow the rules in
`docs/component/versioning.md`; while the version is below 1.0, a minor release may change behaviour.

The evaluation results in `docs/results/` belong to the detector of the first packaged build.
Nothing under "Unreleased" changes what the evaluated detector finds on the dev split.

## [Unreleased]

Read this first. No release has been tagged yet. The version number in this tree is 0.1.0, and a
wheel built from it is named `privacy_gateway-0.1.0-py3-none-any.whl`. That wheel contains
everything listed in this section. The first packaged build (commit `3eea62d` of 7 December 2026,
described at the end of this file) carried the same version number and none of it. So the version
number alone does not tell the two builds apart: `privacy-gateway --version` prints 0.1.0 for both.
Tell them apart by the SHA-256 of the wheel, or by `privacy-gateway init --help`, which only this
tree has. Whether this tree is released as 0.1.0 or as 0.2.0 is an open owner decision
(`docs/product/open_decisions.md`, decision 8). If a wheel of the first build was given to anyone,
it must be 0.2.0.

### Changed (behaviour: read before upgrading)

- The HTTP service refuses a caller key shorter than 16 characters and a key that is still a
  template placeholder such as `replace-with-...`. `deploy/component/env.example` leaves
  `PG_API_KEYS` empty and `kubernetes.yaml` holds no Secret, so a copy nobody edited does not start.
- A value that has a placeholder in one message of a conversation is masked wherever else it appears
  in the same request, also where the detector missed it (`remask_known`, `PG_REMASK_KNOWN`; on by
  default). One word of a masked multi-word name is masked only where it is written with a capital
  inside a sentence.
- In the HTTP service every string in `stop`, `tools`, `tool_choice`, `response_format` and in the
  fields named by `PG_FORWARD_FIELDS` is masked with the rules and with the values the request
  already hides. `model` must be a model id, and `logit_bias` keys must be token numbers.
- The outgoing check reads every string, key and number of a payload as its real text. An ID after
  a line break or a tab in a forwarded field is now found.
- `POST /v1/restore` and `/v1/forget` run inside `PG_MAX_CONCURRENCY`, and the restore text counts
  towards `PG_MAX_TEXT_CHARS`. With the name model each message, text part and tool call counts as
  at least 200 characters towards that limit.
- Two values of the same type share a placeholder only when they are the same value. Email and UPI
  addresses are compared without regard to case and nothing else (`a.nair@...` and `an.air@...` no
  longer share one); dates keep their separators; numbers are still compared without grouping.
- A `Policy` deny entry is masked whole, also when it overlaps a detail the detector found.
- A message field the service does not know is refused only when it carries something. An empty
  field (`"annotations": []`, `"audio": null`) is left out, so a reply can be sent back as history.
  `reasoning` is masked like `content`.
- Tool-call ids that are a UUID or a long hexadecimal string are accepted as issued. Other ids are
  read by the ID rules only.
- A participant `name` made of role words ("supervisor", "researcher", "user_proxy") is accepted
  without asking the name model.
- All string values of one tool-call arguments object are masked in one detector run.
- The `chat` hold profile lets a number through only behind a prefix on a short list of neutral
  ones (`ORD-`, `INV-`, `REF-`, `TKT-`, ...). Any other prefix keeps the hold.
- `PG_VAULT_TTL_SECONDS` below 1 is refused at start.
- A body with `NaN`, `Infinity` or a lone surrogate escape is answered 400 `bad_request`, not 500.
- A model pack found without the `[ner]` extra installed raises `ModelUnavailable` when the
  `Gateway` is created, naming the extra, not `ModuleNotFoundError` on the first request.
- The owner name in front of a vault request id is an HMAC of the caller key under a secret, not a
  plain hash of the key.
- The source archive now carries the reference and product documents, the test results they
  quote, the examples, the deployment files and what `Dockerfile.component` needs. The wheel is unchanged: code only.
- `scripts/check_no_egress.sh --require` exits 77 when the check could not run, and
  `make check-egress` uses it. The script also watches `sendto`, `sendmsg` and `sendmmsg`.
- The CI and release workflows name every GitHub action by commit, not by a tag that can be moved.
  Neither workflow has been run on GitHub yet.

- `Gateway.chat` forgets the placeholder map as soon as the reply is restored. `ChatReply.request_id`
  is then only a correlation id. Pass `keep_map=True` to keep the map for a later `restore`.
- A held request keeps no placeholder map. `Held.request_id` is empty unless the map was asked for
  (`Conversation.commit(keep_held_map=True)`).
- The HTTP service refuses message fields and request fields it does not know (HTTP 400) instead of
  forwarding them unmasked. `user` and `metadata` are dropped and never forwarded.
- The HTTP service limits the text size of a request (`PG_MAX_TEXT_CHARS`) and the number of
  requests masked at the same time (`PG_MAX_CONCURRENCY`). A request over the limit is refused; it
  is not truncated.
- `GET /health` without a key returns the status only. Detector, model pack and vault details need a
  caller key.
- One model pack per process is enforced: asking for a second, different pack in the same process
  is an error, not a silent switch.
- ONNX Runtime telemetry is switched off by the package and by the container images
  (`ORT_DISABLE_TELEMETRY=1`).
- The optional checker LLM must be local: when its address is not on this machine or a private
  network, nothing is sent to it, unless the operator sets `PG_CHECKER_ALLOW_REMOTE=true` on purpose.
- `requires-python` is now `>=3.11,<3.15` (was `<3.13`).
- `cryptography` may be `>=43,<51` (was `<47`). The lock file moves from 46.0.7 to 50.0.2, which
  clears the advisories `pip-audit` reported for 46.0.7.
- The licence list moved from `LICENSES.md` to `THIRD_PARTY_LICENSES.md`. The old file points to
  the new one.

### Added

- `Gateway.guard(redacted)` raises `Held` or `EgressBlocked`, and `Redacted.raise_if_held()`, so the
  manual redact, send, restore path fails closed like `chat` does.
- `privacy_gateway.policy.Policy`: choose the types to mask, values to leave visible, and values or
  detectors to add.
- `privacy_gateway.streaming.StreamRestorer`: restore a reply that arrives in chunks.
- `privacy_gateway.aio.AsyncGateway`: the same steps for asyncio code.
- `privacy_gateway.llm_client.AsyncOpenAICompatible`: the answering-LLM client for asyncio code.
- `PrivacyGatewayError`: one base class for every error the package raises on purpose. Each error
  keeps the built-in base it had (`RuntimeError`, `KeyError`, `TypeError`).
- New names importable from `privacy_gateway`: `AsyncGateway`, `AsyncOpenAICompatible`,
  `StreamRestorer`, `GatewayConfig`, `ConfigError`, `VaultFull`, `ModelPackConflict`,
  `PrivacyGatewayError`.
- A size limit for the vault (`PG_VAULT_MAX_ENTRIES`, default 100000): a full vault raises
  `VaultFull` and the service answers 503 `vault_full`.
- `privacy_gateway.integrations`: an import-guarded LangChain wrapper, behind the new `langchain`
  extra.
- An opt-in `chat` hold profile for short prompts (`hold_profile="chat"`, `PG_HOLD_PROFILE`). The
  default profile, `letters`, is the evaluated behaviour and is unchanged.
- Events for metrics and audit (`on_event`): counts, reason names and timings, never text.
- Settings are checked at start (`privacy_gateway/config.py`): a wrong value stops the service and
  names the variable.
- More CLI commands and a stricter model-pack lifecycle; see `docs/component/cli.md` and
  `docs/component/model-packs.md`.
- Deployment assets in `deploy/component/`: docker compose (one file for the slim image, one for
  the full image), Kubernetes (untested) and systemd.
- Runnable examples in `examples/`, run by `tests/unit/test_examples.py`.
- Package metadata: keywords, classifiers, the third-party notices as a licence file in the wheel.
- CI jobs for Python 3.12, 3.13 and 3.14, the built wheel, the slim image and `pip-audit`; a release
  workflow that attaches the wheel, the source archive and `SHA256SUMS` to a draft GitHub release.
- `SECURITY.md` and this changelog.

### Changed (containers)

- `Dockerfile.component`: base images pinned by digest, OCI labels, no setuid or setgid files,
  telemetry and Hugging Face downloads switched off, licence files of a model pack copied into the
  full image when the pack has them.

### Removed

- The POC's LLM providers (Gemini, the Ollama baseline) are no longer inside the package. They live
  in `api/` with the rest of the POC. The component ships no LLM.

### Not changed

- Detector labels, thresholds and the India and EU rules. The dev-split numbers for system C stay
  as published.

## First packaged build - 2026-12-07 (commit `3eea62d`, version number 0.1.0, not tagged)

First packaged version of the component, taken out of the proof of concept. It was pushed to the
repository. No release was tagged from it and this repository records no delivery of it.

### Added

- `Gateway` with `redact`, `guard`, `restore`, `forget` and `chat`; `Conversation` for several texts
  that share one placeholder numbering; the errors `Held`, `EgressBlocked` and `UnknownRequest`.
- Detectors: `rules` (regular expressions with checksums; India, EU and United States identifiers,
  cards, emails, phone numbers) and `hybrid` (rules plus a GLiNER model on ONNX Runtime, no PyTorch).
- Model packs: `manifest.json`, `model.onnx` and `tokenizer.json`, installed from a folder or an
  archive, offline, each file checked against its SHA-256.
- An encrypted vault for placeholder maps (AES-256-GCM), in memory or in a SQLite file.
- `OpenAICompatible`, a small client for the answering LLM; any `callable(messages) -> str` works
  in its place.
- The HTTP service (`[server]` extra): `POST /v1/chat/completions` in the OpenAI format,
  `/v1/redact`, `/v1/restore`, `/v1/guard` and `GET /health`, configured by `PG_*` variables.
- The `privacy-gateway` command: `pack install|list|use`, `redact`, `doctor`, `serve`.
- `Dockerfile.component` with a `slim` image (mount a model pack) and a `full` image (pack inside).
- Extras `ner`, `torch` and `server`. The plain install needs only pydantic, cryptography and httpx.
