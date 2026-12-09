# Delivery methods

How the component reaches a customer, what each form costs them, and what a release must contain.

Nothing is published to a public package index or a public container registry. Every form is delivered
as files with checksums. Where the files are hosted is an open decision ([open_decisions.md](open_decisions.md)).

## The forms

| Form | Artefact | Command | Size |
|---|---|---|---|
| Library, rules only | `privacy_gateway-0.1.0-py3-none-any.whl` | `pip install privacy_gateway-0.1.0-py3-none-any.whl` | about 43 MB installed |
| Library, hybrid | the wheel and a model pack archive | `pip install "privacy_gateway-0.1.0-py3-none-any.whl[ner]"` then `privacy-gateway pack install <archive> --sha256 <digest>` | about 241 MB with `[ner,server]`, plus about 600 MB for the pack |
| HTTP service | the wheel with `[ner,server]` | `privacy-gateway serve --env-file <file>` | as above |
| Container, slim | an image built from `Dockerfile.component`, target `slim` | `make component-slim` | 515 MB, plus the pack mounted at `/pack` |
| Container, full | the same file, target `full` | `make component-full PACK=<pack folder>` | 1.65 GB |

Sizes of installs and memory were measured on one machine in December 2026. Image sizes are from the
local builds.

## Trade-offs

| Form | Good for | Costs |
|---|---|---|
| Library | The shortest path. No network hop. Full API: policy, conversations, streaming, events | Python only. The host process carries about 1.9 GB of memory in hybrid mode. One model pack per process |
| HTTP service | Any language. An existing OpenAI client changes its base URL and key | One more service to run, secure and monitor. Replies arrive whole, not streamed. TLS and network policy are yours |
| Slim image plus pack | Replace the model without rebuilding the image. A smaller image to scan and ship | Two artefacts to version and verify. The pack must be mounted |
| Full image | One artefact. Nothing to mount | 1.65 GB. A new model means a new image |
| Rules only (any form) | Small and fast: about 45 MB of memory, a few milliseconds per text | Names and addresses are not found reliably. On the sealed test split rules alone masked 68.7% of details |

What every form needs from the customer: the answering LLM, a place for held texts to be reviewed,
and, for a file vault, a key kept away from the vault file.

## What is not offered

- A hosted service.
- An install from a public index. The public index name belongs to an unrelated project.
- A published container image. Images are built locally; linux/amd64 only was built and run.
- Windows and macOS builds. Both are untested.
- Signed artefacts.
- Usage metering. The component makes no outbound calls of its own.

## Release checklist

A release is the set of files below, built from one commit. Each line names how the item is produced.

| Item | How | Check |
|---|---|---|
| Wheel and source archive | `uv build` (or `make wheel`) writes them to `dist/` | `tests/packaging/` checks that only `privacy_gateway/` is inside the wheel, and what the source archive holds. Install the wheel in a clean environment and run `privacy-gateway doctor --self-test` |
| Model pack archive | `scripts/build_model_pack.py` builds the pack folder; the archive is made from it | `privacy-gateway pack verify` re-hashes every file against the manifest |
| Manifest digest of the pack | Printed by `privacy-gateway pack install` and `pack list --json` | Written into `docs/component/model-packs.md` and the release notes, so customers can pass `--sha256` or set `PG_MODEL_PACK_SHA256` |
| `SHA256SUMS` | SHA-256 of the wheel, the source archive and the pack archive | A customer runs `sha256sum -c SHA256SUMS` |
| Parity report | `scripts/compare_model_packs.py --packs fp16` on the dev split (about 10 minutes on CPU) | Must show the pack identical to the PyTorch model on 396 of 396 dev letters, and system C at character recall 0.9995, precision 0.9833, leak rate 0.0126. A pack that differs is not released under the published numbers |
| Third-party licences | `THIRD_PARTY_LICENSES.md` in the wheel; `LICENSE`, `LICENSE.backbone` and `NOTICE` inside the pack | Read the list against `uv.lock` when a dependency changes |
| No-egress check | `make check-egress` (`scripts/check_no_egress.sh --require`): one hybrid redact under `strace` | No connection or datagram to an address that is not loopback. With `--require` a check that could not run (no `strace`, no pack) exits 77 and is a failure, not a pass |
| Dependency audit | `make audit` runs `pip-audit` on what the component installs | No known vulnerability, or each one listed in the release notes |
| Tests, lint, types | The test suite, `ruff check`, `ruff format --check`, `mypy --strict` | All pass |
| Changelog | `CHANGELOG.md`: move "Unreleased" under the new version | Behaviour changes are under "Changed" |
| Container images (if shipped) | `make component-slim`, `make component-full PACK=...` | Start each, wait for `/health` to return 200, run one redact |
| Documents, examples and deployment files | Inside the source archive: `PACKAGE.md`, `CHANGELOG.md`, `SECURITY.md`, `docs/component/`, `docs/product/`, the test results the documents quote, `examples/`, `deploy/component/`, `Dockerfile.component`, `uv.lock`. The wheel holds the code and `PACKAGE.md` only, so the source archive is always delivered with it | `tests/packaging/` checks that the archive holds them. `tests/unit/test_docs_snippets.py` runs the documented examples |

The parity figures above are what `scripts/compare_model_packs.py` printed for the 1.0.0 fp16 pack in
this repository. The report file is written to `runs/model_packs/` and is not committed.

Not part of the checklist yet, because the decision is open: signing, the hosting location, and a
security contact. See [open_decisions.md](open_decisions.md).

## What the customer verifies on receipt

1. `sha256sum -c SHA256SUMS`.
2. `pip install` the wheel in a clean environment; `privacy-gateway --version`.
3. `privacy-gateway pack install <archive> --sha256 <manifest digest>`, with the digest obtained
   through a different channel than the archive.
4. `privacy-gateway doctor --verify --self-test`.
5. Optional: `scripts/check_no_egress.sh --require <pack folder>` from the source archive, and the evaluation on their own sample
   ([evaluation_kit.md](evaluation_kit.md)).
