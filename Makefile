.PHONY: setup test lint up down status report data model eval demo demo-lite llm review-curve final-check final-run deploy-setup deploy deploy-test deploy-logs deploy-down

SPLIT ?= dev

setup:
	@test -f .env || cp .env.example .env
	@test -f .env.secrets || printf 'POSTGRES_PASSWORD=%s\n' "$$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" > .env.secrets
	uv sync --locked --all-groups

test:
	uv run --locked pytest

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	uv run --locked mypy --strict privacy_gateway api eval

status:
	python scripts/status.py $(if $(ME),--me $(ME))

review-curve:  ## held share vs leaks caught by review, per system, from runs/$(SPLIT)
	for s in A B C; do uv run --locked python -m eval.review_curve --split $(SPLIT) --system $$s; done

# Full results table from runs/$(SPLIT)/{A,B,C,D,BLLM}.jsonl into docs/results/$(SPLIT)/. The test split is refused before G3.
report:
	uv run --locked python -m eval.report --split $(SPLIT)

# ---- Docker deployment (docs/deployment.md) ------------------------------
DC = docker compose --env-file .env.secrets

deploy-setup:  ## once: vault key in .env.secrets, build the image, pull the local LLM into its volume
	bash deploy/ensure_vault_key.sh
	$(DC) build gateway
	$(DC) --profile setup run --rm ollama-pull

deploy:  ## start the stack; UI on http://localhost:8000
	$(DC) up --detach --wait proxy gateway ollama

deploy-test:  ## smoke test against the running stack
	bash deploy/smoke_test.sh

deploy-logs:  ## follow the gateway's value-free JSON log
	$(DC) logs --tail=100 -f gateway

deploy-down:  ## stop the stack; the vault and model volumes are kept
	$(DC) down

# the original skeleton targets, kept for the planned Postgres vault (not used by the gateway yet)
up:
	docker compose --env-file .env --env-file .env.secrets --profile postgres up --detach --wait postgres

down:
	docker compose --env-file .env --env-file .env.secrets --profile postgres down

# ---- POC pipeline -------------------------------------------------------

data:  ## regenerate the synthetic dataset (2,000 letters, seed 42)
	uv run python -m datagen.generate --n 2000 --seed 42

model:  ## download the local NER model once (then everything runs offline)
	uv run python -c "from gliner import GLiNER; GLiNER.from_pretrained('urchade/gliner_multi_pii-v1')"

eval:  ## score A/B/C on a split: make eval SPLIT=dev | SPLIT=test (test = sealed, run once)
	HF_HUB_OFFLINE=1 uv run python -m evaluation.run --split $(SPLIT)

final-check:  ## are the preconditions for the single final test run met? (touches nothing)
	uv run --locked python scripts/final_run.py --check

final-run:  ## G3, ONCE: ALLOW_TEST_SPLIT=G3 make final-run  (A, B, C, D on the sealed test split; refuses unless G2 passed)
	uv run --locked python scripts/final_run.py

demo:  ## the product: gateway on the real pipeline + React UI on http://localhost:8000
	uv run --locked python scripts/demo.py

demo-lite:  ## Suraj's single-page demo (app/static) on http://localhost:8000
	HF_HUB_OFFLINE=1 uv run uvicorn app.main:app --port 8000

# Local LLM: llama.cpp server with a quantized GGUF (OpenAI-compatible API on 127.0.0.1:8081)
LLAMA_SERVER ?= llama-server
LLM_GGUF ?= models/qwen3-1.7b-instruct-q4_k_m.gguf

llm:  ## make llm LLAMA_SERVER=/path/to/llama-server LLM_GGUF=/path/to/model.gguf
	"$(LLAMA_SERVER)" -m "$(LLM_GGUF)" --host 127.0.0.1 --port 8081 -c 4096 --reasoning off --alias qwen3-1.7b

# ---- The component as a product (docs/component/container.md) -------------
.PHONY: wheel component-slim component-full audit check-egress

PG_VERSION = $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -n 1)
PACK ?= models/packs/gliner-multi-pii-v1-fp16

wheel:  ## build the wheel and the source archive into dist/
	uv build

component-slim:  ## the service image without a model; mount a model pack at /pack
	docker build -f Dockerfile.component --target slim --build-arg VERSION=$(PG_VERSION) -t privacy-gateway-component:slim .

component-full:  ## the service image with the model pack inside: make component-full PACK=path/to/pack
	docker build -f Dockerfile.component --target full --build-arg VERSION=$(PG_VERSION) --build-context pack=$(PACK) -t privacy-gateway-component:full .

audit:  ## known vulnerabilities in what the component installs (wheel + ner + server extras), from uv.lock
	@mkdir -p outputs
	uv export --locked --no-default-groups --extra ner --extra server --no-emit-project --no-hashes -q -o outputs/component-requirements.txt
	uvx pip-audit -r outputs/component-requirements.txt --no-deps --disable-pip

check-egress:  ## the detector makes no network call of its own; fails (77) when the check cannot run
	bash scripts/check_no_egress.sh --require
