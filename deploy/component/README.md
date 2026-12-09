# Deploying the Privacy Gateway service

Files for running the component as a service next to your own application. If your pipeline is in
Python, you may not need any of this: `pip install` the wheel and call the library.

| File | For |
|---|---|
| `env.example` | Template for the settings and keys. Used by compose and systemd. |
| `docker-compose.yml` | One container on one host from the slim image, with the hardening flags, the model pack mounted and a volume for the vault. |
| `docker-compose.full.yml` | The same for the full image, which has the model pack inside: no pack mount. |
| `kubernetes.yaml` | A Deployment (one replica) and a Service. The Secret is created by a command in its comments. **Untested.** |
| `privacy-gateway.service` | A systemd unit for a host where the wheel is installed in a virtual environment. |

The settings are explained in `docs/component/container.md`. These files are separate from the
`docker-compose.yml` and `deploy/` scripts in the repository root, which run the original
proof-of-concept stack.

## docker compose

```bash
# from the repository root
make component-slim                                  # builds privacy-gateway-component:slim
cd deploy/component
cp env.example .env && chmod 600 .env                # then fill in the keys
PG_PACK_DIR=/path/to/gliner-multi-pii-v1-fp16 docker compose up -d
curl -s http://127.0.0.1:8200/health
```

`make` needs the repository's Makefile. From the unpacked source archive, which has no Makefile, build
with the two `docker build` commands in `docs/component/container.md`.

`PG_PACK_DIR` is the model pack folder on the host (default `./pack`). `PG_PORT` changes the host
port (default 8200).

`env.example` leaves `PG_API_KEYS` empty, and the service refuses to start without a key. So a copy
that nobody filled in does not run: the container exits with `error: set PG_API_KEYS ...` and
restarts until the key is there. A key must have at least 16 characters, and a template value
such as `replace-with-...` is refused. `privacy-gateway init --env-file .env` writes a file with a
new random caller key and vault key, if you have the wheel installed on the host.

For the full image, which has the model pack inside, use the second file. It is the same service
without the pack mount:

```bash
make component-full PACK=/path/to/gliner-multi-pii-v1-fp16   # from the repository root
cd deploy/component
docker compose -f docker-compose.full.yml up -d
```

Do not run the full image with `docker-compose.yml`: that file mounts `PG_PACK_DIR` over `/pack`,
which hides the pack in the image, and the service stops with `no manifest.json in model pack /pack`.

For a file vault, uncomment `PG_VAULT_PATH=/data/vault.db` and `PG_VAULT_KEY` in `.env`. The maps
are then kept in the named volume `vault`.

## Kubernetes

Read the comments at the top of `kubernetes.yaml` first. Use the `full` image, pushed to a registry
of your own. The file holds no Secret: create it with the `kubectl create secret` command in those
comments, or from your own secret store. Without the Secret the pod does not start. Keep one replica: the placeholder maps are not shared between pods, and the SQLite
vault is not a shared vault.

## systemd

The steps are in the comments at the top of `privacy-gateway.service`. The unit runs the service
as its own user, reads `/etc/privacy-gateway/env`, may write only to `/var/lib/privacy-gateway`,
and is limited to 3 GB of memory.

## What was tested, and what was not

Tested on one x86-64 Linux machine on 7 December 2026:

- `docker compose -f deploy/component/docker-compose.yml config` accepts the file (Docker Compose
  2.40).
- `docker compose up -d` with this file, the slim image built from `Dockerfile.component`, the fp16
  model pack and a file vault in `.env`: `/health` answered 200 after about 11 seconds, and
  `examples/10_service_curl.sh` ran through redact, guard, restore and forget. The stack was then
  removed with `docker compose down -v`.
- The same image with `docker run` and the same restrictions (`--read-only`, `--cap-drop ALL`,
  `no-new-privileges`, tmpfs `/tmp`, 3 GB memory limit), with the keys read from mounted files
  (`PG_API_KEYS_FILE`, `PG_VAULT_KEY_FILE`).
- `systemd-analyze verify privacy-gateway.service` (systemd 259) reported one thing: the command
  `/opt/privacy-gateway/venv/bin/privacy-gateway` does not exist on the machine it was checked on.
  With the path pointed at an installed `privacy-gateway` command it reported nothing.
- `kubernetes.yaml` parses as YAML.
- On 9 December 2026, on the same machine: `docker compose -f docker-compose.full.yml up -d` with
  the full image. With `env.example` copied to `.env` and not edited, the container stopped with
  `error: set PG_API_KEYS ...` and `/health` never answered. With a generated key in `.env`,
  `/health` answered 200 after about 8 seconds and `/v1/redact` masked a name and a phone number.
  The stack was then removed with `docker compose down -v`.

Not tested:

- A chat request through the deployed service to a real answering LLM. Only the endpoints that need
  no upstream were called.
- `kubernetes.yaml` was never applied to a cluster and never dry-run (`kubectl` was not available).
- The systemd unit was never installed or started. The sandbox settings (`ProtectSystem=strict`
  and the others) were not exercised with the service running.
- The `full` image with a file vault, with Kubernetes or with systemd.
- arm64, and any host other than Linux.
- Behaviour under load, and more than one replica.
