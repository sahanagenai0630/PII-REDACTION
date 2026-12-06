# Deployment: Docker on one machine

How to run the Privacy Gateway as a set of containers, test it, operate it and remove it.
Synthetic data only. For running from source without Docker, see the README's Quick start.

## What runs

```
 your browser ──► 127.0.0.1:8000 ──► proxy (nginx) ──► gateway (API + UI + detector + vault) ──► ollama (Qwen3.5-4B)
                                      edge + core        core only: no internet                   core only: no internet
```

| Service | Image | Network | Internet | Purpose |
|---|---|---|---|---|
| `proxy` | `nginxinc/nginx-unprivileged:1.27-alpine` | edge, core | yes (holds no data) | the only published port, bound to the host's **127.0.0.1**; security headers |
| `gateway` | `privacy-gateway:latest` (built from `Dockerfile`) | core | **no** | API, UI, detector (GLiNER, baked into the image), encrypted vault, hold logic, restore |
| `ollama` | `ollama/ollama` | core | **no** | local LLM for the round trip and system D |
| `ollama-pull` | `ollama/ollama` | edge | yes | one-off setup step: downloads the LLM into the model volume, then exits |
| `postgres` | `postgres:16-alpine` | core | no | planned vault backend, **not used**; only starts with `--profile postgres` |

`core` is a Docker network with `internal: true`: containers on it have no route to the internet.
The smoke test proves it from inside both `gateway` and `ollama`.

Every long-running service is hardened: read-only root filesystem, all Linux capabilities dropped,
`no-new-privileges`, writable space only in `tmpfs` and named volumes. The gateway runs as a non-root
user (uid 10001).

## Requirements

- Linux with Docker Engine 24+ and the Compose and buildx plugins
  (Ubuntu: `sudo apt install docker.io docker-compose-v2 docker-buildx`; your user in the `docker` group)
- 8 CPU threads and 16 GB RAM recommended (the LLM alone takes about 4 GB)
- About 17 GB of free disk: gateway image 4.0 GB, `ollama/ollama` image 8.6 GB (it ships GPU libraries),
  LLM weights 3.4 GB, nginx 0.1 GB
- Internet access **only for setup** (image build and model pull). The running stack needs none.

## First-time setup

```sh
git clone -b suraj git@github.com:sahanagenai0630/PII-REDACTION.git
cd PII-REDACTION
make deploy-setup
```

`make deploy-setup`:
1. creates `VAULT_KEY` (a random 256-bit key) in `.env.secrets` if it is not there yet. The file is
   git-ignored and owner-only. **Back this key up**: without it the stored placeholder maps can't be read.
2. builds the `privacy-gateway` image. It builds the UI, installs the locked Python dependencies
   (CPU-only PyTorch) and downloads the detector model into the image. This takes 10-20 minutes the first time.
3. pulls `qwen3.5:4b` into the `ollama_models` volume, about 3.4 GB.

## Start, test, stop

```sh
make deploy        # start proxy, gateway, ollama; waits until healthy (about 1-2 min)
make deploy-test   # smoke test, see below
make deploy-logs   # follow the gateway log (JSON, never letter text or values)
make deploy-down   # stop; the vault and model volumes are kept
```

Then open <http://localhost:8000>.

`make deploy-test` (`deploy/smoke_test.sh`) runs against the live stack and prints PASS or FAIL for each check:

| # | Check |
|---|---|
| 1 | every component reports `ok` (detector, model, ollama, vault, proxy) |
| 2 | the UI is served with a Content-Security-Policy header |
| 3 | the browser on this machine gets the two demo role keys |
| 4 | a letter is redacted: placeholders, none of the real values |
| 5 | round trip through the local LLM: the reply holds no real value, and the restored reply exists |
| 6 | the viewer role is refused restore (403) |
| 7 | the vault survives a gateway restart (restore after restart returns the real PAN) |
| 8 | `gateway` cannot reach the internet |
| 9 | `ollama` cannot reach the internet |
| 10 | only the proxy publishes a port, and only on 127.0.0.1 |
| 11 | the gateway runs as non-root on a read-only filesystem, and its logs carry no letter values |

## MVP in the deployment (6 Dec 2026)

The same stack serves the MVP (`/v2`, the product UI and the browser extension):

- The image also carries `mvp/`, `extension/`, `configs/custom_terms.yaml`, `app/static/mvp_samples.json`
  and `data/mvp/sample_reviews.csv`.
- The company's word list is written to `/data/runtime` (`CUSTOM_TERMS_PATH`), a named volume `runtime`, so
  edits made in Your words survive restarts. The rest of the file system stays read-only.
- `deploy/nginx.conf`: the `/v2/` routes accept bodies up to 26 MB (files up to the gateway's 25 MB limit);
  every other route keeps 256 KB.
- `deploy/smoke_test.sh` section 9 adds seven MVP checks: routes served, a US review masked, one numbering per
  chat, a file read and masked, bodies over 256 KB reaching the gateway, the extension download, and the word
  list volume writable.
- Checked on 6 Dec by starting the gateway from exactly the files the image copies: health ok, and every MVP
  check passed.

After pulling, rebuild: `make deploy-setup` (or `docker compose --env-file .env.secrets build gateway`), then
`make deploy` and `make deploy-test`.

## Tested on 30 Nov 2026

Intel i7-8665U (8 threads, CPU only), 16 GB RAM, Ubuntu, Docker 29.1.3, Compose 2.40.3, buildx 0.30.1.

| Step | Result |
|---|---|
| `make deploy-setup` | image `privacy-gateway:latest` 3.98 GB. The detector model download took 3.3 min; a first attempt failed on a dropped Hugging Face connection, so the build now retries up to 3 times |
| `make deploy` | proxy, gateway and ollama up; gateway healthy after the detector loaded (about 1 min) |
| `make deploy-test` | **12 of 12 checks passed** in 47 s (round trip and gateway restart included) |
| Isolation, checked by hand | gateway: no DNS for internet names; ollama: no connection to 1.1.1.1, but reaches the gateway inside `core`; a container on `edge` reaches the internet (positive control) |
| UI through the proxy | loads with roles, LLM label and results; no Content-Security-Policy errors in the browser console |

## Configuration

Set in `.env.secrets` (read by `make deploy*` through `--env-file`), or exported before the command:

| Variable | Default | Meaning |
|---|---|---|
| `VAULT_KEY` | created by `make deploy-setup` | 64 hex characters, AES-256 key of the vault. Required: the stack refuses to start without it |
| `VAULT_TTL_SECONDS` | `86400` | how long a placeholder map is kept |
| `GATEWAY_PORT` | `8000` | host port of the proxy (always on 127.0.0.1) |
| `OLLAMA_MODEL` | `qwen3.5:4b` | `qwen3.5:2b` or `0.8b` for faster, weaker replies (pull it first) |
| `OLLAMA_IMAGE_TAG` | `latest` | pin an Ollama version for repeatable deployments |

Fixed in `docker-compose.yml` for this deployment: `LLM_PROVIDER=ollama` (the external Gemini path is
not available, because the gateway has no internet), `SYNTHETIC_ONLY=true`, `DEMO_MODE=true`.

## Data and backups

| Volume | Holds | Losing it means |
|---|---|---|
| `privacy-gateway_vault` | `vault.db`: encrypted placeholder maps, 24 h expiry | restored replies for recent requests are impossible; nothing else |
| `privacy-gateway_ollama_models` | the LLM weights | run `make deploy-setup` again to re-download |

The vault is useless without `VAULT_KEY`, and the key is useless without the vault. Keep them apart.
To back up the vault:

```sh
docker run --rm -v privacy-gateway_vault:/v -v "$PWD":/b alpine tar czf /b/vault-backup.tgz -C /v .
```

The review queue and the restore audit log are kept in memory and reset when the gateway restarts.

## Updating

```sh
git pull
make deploy-setup   # rebuilds the image; the model pull is quick when nothing changed
make deploy
make deploy-test
```

## Removing everything

```sh
make deploy-down
docker volume rm privacy-gateway_vault privacy-gateway_ollama_models   # permanently deletes the vault and the model
docker image rm privacy-gateway:latest
```

## Security notes

- **Only 127.0.0.1.** The stack is reachable from this machine only. Do not change the proxy's port
  binding to `0.0.0.0`: `DEMO_MODE` hands the two role keys to the browser. For shared use, turn
  `DEMO_MODE` off, issue keys through `GATEWAY_API_KEYS`, and put TLS in front.
- **Fonts.** The UI loads the Google Sans font from Google in the browser. No letter data goes there.
  For an air-gapped site, host the font file locally and drop the two font hosts from the CSP in
  `deploy/nginx.conf`.
- **System D sends unredacted context** around uncertain spans to the LLM, so the LLM must stay
  local (as it is here) for anything other than synthetic letters.
- Threat model, controls and tests: [`security.md`](security.md).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `unknown command: docker compose` | the Compose plugin is missing: `sudo apt install docker-compose-v2 docker-buildx` |
| `VAULT_KEY missing` | run `make deploy-setup`, or add the key to `.env.secrets` |
| UI says "Offline stub LLM" | the model is not in the volume: `make deploy-setup` (the pull step) |
| `make deploy` waits, then times out | the gateway is still loading the detector; check `make deploy-logs`. First start takes about a minute |
| Port 8000 in use | another server is running (for example `make demo`); stop it or set `GATEWAY_PORT=8010` |
| LLM replies take 1-2 minutes | CPU only. Use a smaller `OLLAMA_MODEL`, or give the machine a GPU and the `ollama` service GPU access |
