.PHONY: setup test lint up down status

setup:
	@test -f .env || cp .env.example .env
	@test -f .env.secrets || printf 'POSTGRES_PASSWORD=%s\n' "$$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" > .env.secrets
	uv sync --locked --all-groups

test:
	uv run --locked pytest

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	uv run --locked mypy --strict contracts idformats api eval

status:
	python scripts/status.py $(if $(ME),--me $(ME))

up:
	docker compose --env-file .env --env-file .env.secrets up --detach --wait

down:
	docker compose --env-file .env --env-file .env.secrets down
