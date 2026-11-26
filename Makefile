.PHONY: setup test lint up down status report data model eval demo llm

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
	uv run --locked mypy --strict contracts idformats api eval pipeline

status:
	python scripts/status.py $(if $(ME),--me $(ME))

# Full results table from runs/$(SPLIT)/{A,B,C,D,BLLM}.jsonl into docs/results/$(SPLIT)/. The test split is refused before G3.
report:
	uv run --locked python -m eval.report --split $(SPLIT)

up:
	docker compose --env-file .env --env-file .env.secrets up --detach --wait

down:
	docker compose --env-file .env --env-file .env.secrets down

# ---- POC pipeline -------------------------------------------------------

data:  ## regenerate the synthetic dataset (2,000 letters, seed 42)
	uv run python -m datagen.generate --n 2000 --seed 42

model:  ## download the local NER model once (then everything runs offline)
	uv run python -c "from gliner import GLiNER; GLiNER.from_pretrained('urchade/gliner_multi_pii-v1')"

eval:  ## score A/B/C on a split: make eval SPLIT=dev | SPLIT=test (test = sealed, run once)
	HF_HUB_OFFLINE=1 uv run python -m evaluation.run --split $(SPLIT)

demo:  ## web UI + API on http://localhost:8000
	HF_HUB_OFFLINE=1 uv run uvicorn app.main:app --port 8000

# Local LLM: llama.cpp server with a quantized GGUF (OpenAI-compatible API on 127.0.0.1:8081)
LLAMA_SERVER ?= llama-server
LLM_GGUF ?= models/qwen3-1.7b-instruct-q4_k_m.gguf

llm:  ## make llm LLAMA_SERVER=/path/to/llama-server LLM_GGUF=/path/to/model.gguf
	"$(LLAMA_SERVER)" -m "$(LLM_GGUF)" --host 127.0.0.1 --port 8081 -c 4096 --reasoning off --alias qwen3-1.7b
