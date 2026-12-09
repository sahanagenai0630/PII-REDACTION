# Running the service in a container

`Dockerfile.component` builds the Privacy Gateway service: the `privacy-gateway` package, ONNX
Runtime and the HTTP server. There is no PyTorch, no user interface and no LLM in the image. The
service masks a request, forwards it to the LLM endpoint you configure, and restores the reply.

Use the container when your pipeline is not written in Python, or when you want the component as a
sidecar. In a Python pipeline you can call the library directly and need no container.

Ready-made files for docker compose, Kubernetes and systemd are in `deploy/component/`.

## Getting the image

Build it locally. No registry has been named for this project yet, so there is nothing to pull.

Two images come from the same file:

| Image | Model | When to use |
|---|---|---|
| `slim` | none inside; mount a model pack folder at `/pack` | you want to replace the model without rebuilding |
| `full` | the model pack is copied into the image | you want one artefact and nothing to mount |

```bash
# from the repository root
make component-slim
make component-full PACK=models/packs/gliner-multi-pii-v1-fp16
```

The same without `make`:

```bash
docker build -f Dockerfile.component --target slim --build-arg VERSION=0.1.0 \
  -t privacy-gateway-component:slim .

docker build -f Dockerfile.component --target full --build-arg VERSION=0.1.0 \
  --build-context pack=models/packs/gliner-multi-pii-v1-fp16 \
  -t privacy-gateway-component:full .
```

`VERSION` only fills the image label `org.opencontainers.image.version`. The pack folder for `full`
must hold `manifest.json`, `model.onnx` and `tokenizer.json`. If it also holds `LICENSE`,
`LICENSE.backbone` and `NOTICE`, they are copied too. How to get or build a pack is in
`docs/component/model-packs.md`.

The base image and the `uv` image are pinned by digest in the Dockerfile. To move to a newer base,
run `docker buildx imagetools inspect python:3.11-slim-bookworm` and replace the digest.

## Running it

```bash
export PG_API_KEYS="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"

docker run --rm \
  --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp --memory 3g \
  -p 127.0.0.1:8200:8000 \
  -v "$PWD/models/packs/gliner-multi-pii-v1-fp16:/pack:ro" \
  -e PG_API_KEYS \
  -e PG_UPSTREAM_URL=https://llm.example/v1 \
  -e PG_UPSTREAM_API_KEY \
  privacy-gateway-component:slim
```

For the `full` image leave out the `-v ...:/pack:ro` line.

What the flags do:

| Flag | Why |
|---|---|
| `--read-only` | the service writes nothing to its own file system |
| `--tmpfs /tmp` | a small in-memory scratch folder, the only writable place besides `/data` |
| `--cap-drop ALL` | the service needs no Linux capability |
| `--security-opt no-new-privileges` | a process inside cannot gain privileges; the image also has no setuid or setgid files |
| `--memory 3g` | a ceiling above the measured use (see below) |
| `-p 127.0.0.1:8200:8000` | reachable from this machine only; put your own TLS proxy in front before opening it wider |
| `-e PG_API_KEYS` (no value) | passes the variable from your shell, so the key is not in the command line or shell history |

The service runs as user `app`, uid and gid 10001. It speaks plain HTTP: terminate TLS in front of it.

Then, from another shell:

```bash
curl -s http://127.0.0.1:8200/health
curl -s http://127.0.0.1:8200/v1/redact \
  -H "Authorization: Bearer $PG_API_KEYS" -H "Content-Type: application/json" \
  -d '{"text": "Please call Eleanor Whitfield about PAN ABCPE1234F."}'
```

The second call returns `"text": "Please call [NAME_1] about PAN [PAN_1]."`. The endpoints are
described in `docs/component/http-api.md`.

## Settings

All settings are environment variables. A wrong value stops the start and names the variable.
`deploy/component/env.example` is a template.

Required:

| Variable | Meaning |
|---|---|
| `PG_API_KEYS` | Keys callers must send as `Authorization: Bearer <key>`, comma-separated, at least 16 characters each. `PG_API_KEYS_FILE` reads them from a file, one per line. Without keys the service refuses to start, unless `PG_NO_AUTH=true` is set on purpose. A template value such as `replace-with-...` is refused. |
| `PG_UPSTREAM_URL` | Base URL of the answering LLM, any OpenAI-compatible endpoint. Needed for `/v1/chat/completions`; `/v1/redact`, `/v1/restore` and `/v1/guard` work without it. |

Optional:

| Variable | Default | Meaning |
|---|---|---|
| `PG_UPSTREAM_API_KEY` | none | Key for the answering LLM. Callers never see it. `PG_UPSTREAM_API_KEY_FILE` reads it from a file. |
| `PG_DETECTOR` | `hybrid` | `hybrid` (rules plus the name model, needs a pack) or `rules` (no model: names and addresses are found only next to a cue phrase such as "Dear" or "Name:", which is not reliable). |
| `PG_MODEL_PACK` | `/pack` in the images | Folder of the model pack. |
| `PG_VAULT_PATH` | none (memory) | File for the encrypted placeholder maps, for example `/data/vault.db`. Needs a key. |
| `PG_VAULT_KEY` | none | 64 hex characters. `PG_VAULT_KEY_FILE` reads it from a file. |
| `PG_MAX_TEXT_CHARS` | `50000` | Most characters of text masked in one request. A longer request is refused, not cut. With the `hybrid` detector each message, text part and tool call counts as at least 200 characters (see `docs/component/http-api.md`, Limits). |
| `PG_MAX_CONCURRENCY` | `4` | Requests masked at the same time. Others wait briefly, then get HTTP 429. |
| `PG_HOLD_PROFILE` | `letters` | `letters` (the evaluated behaviour) or `chat` (holds fewer short prompts; see `docs/component/chat-profile.md`). |

The full list, including the less common settings, is in `docs/component/configuration.md`.

The images also set `ORT_DISABLE_TELEMETRY=1`, `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`. Leave
them as they are.

## Health check

`GET /health` needs no key.

- It returns HTTP 200 and `{"status": "ok"}` when the service can mask requests.
- While the model is loading, the port does not answer at all: the images load the model before
  they open the port, so a connection is refused until the service is ready. (HTTP 503 with
  `{"status": "loading"}` exists only for `create_app()` run under your own web server without
  loading the model first.)
- With a valid caller key it also reports the version, detector, model pack, vault type and whether
  an upstream is configured. Without a key it reports the status only.
- It never returns request content.

The image has a Docker `HEALTHCHECK` that calls this endpoint every 15 seconds, with a 60 second
start period. With the `hybrid` detector the model is loaded before the port answers, so give
orchestrators a start-up allowance (the Kubernetes file uses 120 seconds).

The health check does not call the answering LLM. A wrong `PG_UPSTREAM_URL` shows up as an error on
the first chat request, not in `/health`.

## Keeping placeholder maps across restarts

By default the maps live in memory: after a restart, an earlier `request_id` can no longer be
restored. `/v1/chat/completions` masks and restores inside one request and is not affected.

To keep them, mount a volume at `/data` and give the vault a key from a secret file:

```bash
python3 -c 'import secrets; print(secrets.token_hex(32))' > vault.key && chmod 600 vault.key

docker run --rm \
  --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp --memory 3g \
  -p 127.0.0.1:8200:8000 \
  -v "$PWD/models/packs/gliner-multi-pii-v1-fp16:/pack:ro" \
  -v privacy-gateway-vault:/data \
  -v "$PWD/vault.key:/run/secrets/vault_key:ro" \
  -e PG_VAULT_PATH=/data/vault.db \
  -e PG_VAULT_KEY_FILE=/run/secrets/vault_key \
  -e PG_API_KEYS -e PG_UPSTREAM_URL=https://llm.example/v1 \
  privacy-gateway-component:slim
```

The key file must be readable by uid 10001 inside the container. With a plain bind mount that means
the host file must be readable by that uid; Docker and Kubernetes secrets handle this for you.

- The vault file is encrypted with AES-256-GCM. It still holds personal data: whoever has the file
  and the key can read the real values. Keep the key out of the volume and out of its backups.
- If the key is lost, the stored maps cannot be read. There is no recovery.
- The SQLite vault is for one container. It is not a shared vault: do not point two replicas at
  the same file.

## No outbound route except the upstream

The service makes one kind of outbound call: to `PG_UPSTREAM_URL`. The optional checker LLM, when
switched on, is a second one and must be local. Nothing is downloaded at run time.

You can enforce that from outside:

- **No network at all.** With `--network none` the service still starts and masks text. That is
  enough when you only call it from inside the same network namespace, and it shows that start-up
  needs no network.
- **Only the upstream.** Put the container on a Docker network created with `--internal`, together
  with the upstream LLM or a proxy that reaches it, and publish no route to the internet. In
  Kubernetes, use a NetworkPolicy that allows egress to the upstream only. On a single host, use
  the host firewall.

`scripts/check_no_egress.sh` (`make check-egress`) checks that the detector opens no network
connection of its own.

## Measured sizes

These are measurements on one machine (x86-64 Linux, CPU only), not guarantees.

From the December 2026 audit, before the changes listed in the changelog:

| | |
|---|---|
| `slim` image | 511 MB |
| `full` image, fp16 pack inside | 1.64 GB |
| Memory, fp16 pack loaded | about 1.9 GB resident |
| With a 1 GiB memory limit | the container was killed |
| Ready after start, `hybrid` | about 11 s |

Measured again on 7 December 2026, with the image built from this Dockerfile and run with the
flags shown above:

| | |
|---|---|
| `slim` image | 515 MB |
| `full` image, fp16 pack with its licence files inside | 1.65 GB |
| Ready after start, `hybrid`, fp16 pack mounted | 11.2 s |
| Memory after start and one request, `hybrid` | 1.85 GiB |
| Ready after start, `rules` | under 5 s |
| Memory, `rules` | 52 MiB |
| Starts and masks with `--network none`, `hybrid` | yes |
| Setuid or setgid files in the image | none |

Not measured: throughput, latency under load, memory under concurrent requests, and anything on a
GPU. Plan the memory limit with room above the figure here, and test with your own traffic.

## What is untested

- **arm64.** The image was built and run on linux/amd64 only. The pinned digests are multi-platform
  indexes, but no arm64 build or run was done.
- **Kubernetes.** `deploy/component/kubernetes.yaml` was not applied to a cluster.
- **The Docker `--internal` network and firewall set-ups** described above. Only `--network none`
  was run.
- **Windows and macOS hosts.**
