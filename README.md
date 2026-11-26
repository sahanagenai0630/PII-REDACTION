# PII redaction before LLM

A synthetic-data proof of concept for detecting and redacting personal data in
banking and insurance correspondence before text is sent to an external LLM.
The project brief in [`docs/project_brief.md`](docs/project_brief.md) is the
source of truth for scope, safety rules, contracts, evaluation gates, and
deliverables.

## Local setup

Requirements: Python 3.11 or 3.12, [uv](https://docs.astral.sh/uv/), Docker,
and Docker Compose.

```sh
make setup
make test
make lint
make up
```

`make setup` installs the locked Python dependencies, copies `.env.example` to
`.env` if needed, and creates a local database password in the ignored
`.env.secrets` file. The Compose database is attached only to the internal
`core` network. Stop it with `make down`.

All data must be synthetic. Do not put customer information, real identifiers,
or credentials in source files, fixtures, prompts, or logs. See the project
brief before starting work; task ownership and progress are tracked in
[`TRACKER.md`](TRACKER.md).
