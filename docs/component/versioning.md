# Versioning

## Version numbers

The package uses semantic versioning: `MAJOR.MINOR.PATCH`. The version is in
`privacy_gateway.__version__` and `privacy-gateway --version`.

The current version is 0.1.0.

## The pre-1.0 rule

While the major version is 0:

- A minor release (0.1 to 0.2) may change or remove public API and may change behaviour. Each such
  change is listed in [../../CHANGELOG.md](../../CHANGELOG.md) under "Changed", with what to do.
- A patch release (0.1.0 to 0.1.1) does not remove or rename public API. It fixes bugs. A fix that
  makes the component stricter (masks more, holds more, refuses more) can arrive in a patch release.
- Pin the exact version in production and read the changelog before upgrading.

From 1.0 on, a breaking change needs a new major version.

## What counts as public API

Public:

- Every name in `privacy_gateway.__all__`.
- `privacy_gateway.aio.AsyncGateway`, `privacy_gateway.streaming.StreamRestorer`,
  `privacy_gateway.llm_client.AsyncOpenAICompatible`, `privacy_gateway.policy.Policy`,
  `privacy_gateway.config.GatewayConfig` and `ConfigError`, and the documented helpers in
  `privacy_gateway.messages`.
- The HTTP endpoints, fields and error codes in [http-api.md](http-api.md) and [openapi.yaml](openapi.yaml).
- The CLI commands, options and exit codes in [cli.md](cli.md).
- The environment variables in the supported table of [configuration.md](configuration.md).
- The model pack format `privacy-gateway-model-pack/1`.
- The placeholder form `[LABEL_n]`, the entity type names, the hold reason names and the leftover kinds.

Not public, and free to change in any release:

- Everything under `privacy_gateway.engine`, `privacy_gateway.idformats` and
  `privacy_gateway.contracts` that is not re-exported from the package root.
- Names that start with an underscore.
- The evaluation settings listed as not supported in [configuration.md](configuration.md).
- The exact wording of error messages and log lines. Match on exception types, error codes and
  reason names.
- The proof-of-concept code outside the package: `api/`, `app/`, `ui/`, `eval/`, `evaluation/`, `datagen/`.
- `privacy_gateway.integrations` is public but marked experimental: it has unit tests only.

## Detection is behaviour, not API

What the detector finds can change between releases: a new rule, a new model pack. This is the
change that matters most to a user and the one a type checker cannot see.

- The evaluation results in `docs/results/` belong to version 0.1.0 with the PyTorch model, and by
  the parity check to the fp16 pack `gliner-multi-pii-v1-fp16` 1.0.0.
- A release that changes what the evaluated detector finds on the dev split says so in the changelog
  and needs a new evaluation before the published numbers apply to it.
- New behaviour is added as opt-in where possible, as with the `chat` hold profile.

## Model packs and the package

A model pack has its own name and version in its manifest (for example `gliner-multi-pii-v1-fp16`,
1.0.0) and a format identifier, `privacy-gateway-model-pack/1`.

- The package loads packs of format 1. A pack of an unknown format is refused.
- The package and the pack are released separately. A new pack does not need a new package, and a new
  package does not need a new pack, as long as the format is the same.
- A pack is released with a parity report from `scripts/compare_model_packs.py`: its detections
  compared with the PyTorch model on the dev split. The 1.0.0 fp16 pack was identical on 396 of 396
  letters.
- Pin a pack by its manifest digest (`PG_MODEL_PACK_SHA256`) so an upgrade is a deliberate step.

Compatibility tested so far: package 0.1.0 with pack `gliner-multi-pii-v1-fp16` 1.0.0. No other
combination exists yet.

## Deprecation

- A name or setting that is replaced keeps working for at least one minor release and is listed in
  the changelog under "Deprecated".
- Older environment variable names (`VAULT_PATH`, `PII_MODEL_PACK`, `OLLAMA_URL` and the others in
  [configuration.md](configuration.md)) are aliases. The `PG_` name wins when both are set. The
  aliases stay at least until 1.0.
- `LICENSES.md` moved to `THIRD_PARTY_LICENSES.md`. The old file is a pointer.

## Support

No support period is promised for any version. Security fixes go into the latest release only. See
[../../SECURITY.md](../../SECURITY.md).
