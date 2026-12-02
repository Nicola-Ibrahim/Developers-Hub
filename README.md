# Developers-Hub

Developers-Hub is a self-service internal developer platform and backend engineering project. It provides identity and access management, durable resource provisioning, and application delivery through a Python modular monolith.

**Stack:** Python 3.12 · FastAPI · PostgreSQL · SQLAlchemy · Dishka · Docker · Open Policy Agent

## Capabilities

- **Identity:** accounts, browser sessions, API tokens, project roles, and authorization.
- **DeveloperPlatform:** project membership, temporary PostgreSQL resources, leases, operations, and application delivery.
- **Durable execution:** workers claim jobs from PostgreSQL, perform external effects outside database transactions, and persist outcomes for retries and recovery.
- **Starter applications:** versioned FastAPI, Node.js, and ASP.NET Core templates, with optional GitHub integration.

## Architecture

Identity and DeveloperPlatform are bounded contexts in one API application. The backend runtime assembles their modules and dependency containers. Separate worker processes execute long-running resource and delivery operations.

![Developers-Hub system context](docs/c4/system-context.svg)

[Editable system context](docs/c4/system-context.drawio) · [Container view](docs/c4/containers.svg) · [Editable container view](docs/c4/containers.drawio) · [Architecture details](docs/architecture.md) · [Diagram index](docs/README.md)

The frontend is an external system that consumes the API. Its source and deployment are maintained outside this repository.

## Run the backend locally

Requires Docker Engine or Docker Desktop, Docker Compose v2, Python 3.12+, and `uv`.

```sh
uv sync --frozen
cp .env.example .env
# Set the local database and OPA URLs in .env as documented there.
docker compose up --build
```

Compose runs PostgreSQL, OPA, migrations, and the API for local backend development and testing. It does not start resource or delivery workers. See [local development](#development) for host-native commands.

- API documentation at <http://127.0.0.1:8000/docs>
- Readiness at <http://127.0.0.1:8000/health/ready>

Stop local services with `docker compose down`. The PostgreSQL volume is named and retained by Compose. To remove it, use an explicit volume removal command after confirming its data is disposable.

## Development

Run migrations explicitly and start the API from the repository root:

```sh
uv run alembic upgrade head
uv run fastapi dev --host 127.0.0.1 --port 8000
```

Workers run as separate processes and require a configured provider:

```sh
uv run python -m devops_platform.infra.provisioning.workers.resource_worker
uv run python -m devops_platform.infra.provisioning.workers.application_worker
```

Run checks with:

```sh
uv run ruff check src migrations tests
uv run ruff format --check src migrations tests
uv run mypy src
uv run pytest -q tests/unit
```

Integration tests may require a disposable PostgreSQL database or Docker depending on the test. See [tests](tests/) and [CI](.github/workflows/platform-ci.yml).

## Repository map

| Path | Responsibility |
| --- | --- |
| `src/api/` | FastAPI routes and transport schemas |
| `src/identity/` | Identity bounded context |
| `src/devops_platform/` | DeveloperPlatform bounded context, including provisioning and delivery adapters |
| `src/shared/` | Cross-context technical primitives |
| `src/backend.py` | Backend runtime lifecycle and dependency assembly |
| `tests/` | Unit, integration, and acceptance coverage |
| `migrations/` | Alembic migration history |
| `infrastructure/` | Hosting and operations, local AWS Emulator, Terraform, OPA, Ansible, and monitoring |
| `scripts/` | Local developer tooling |
| `docs/` | Architecture documentation and diagrams |

DeveloperPlatform workers use durable operation records and preserve resource identity through scoped ownership labels and reconciliation. Terraform state and production hosting configuration remain separate from local emulator state. The [infrastructure guide](infrastructure/README.md) documents operational boundaries.

## Status

This repository is an actively evolving backend and platform engineering project. Local Docker provisioning is implemented. Production cloud provisioning and SSE progress streaming are not part of the current application behavior. Hosting Terraform describes an optional target and does not indicate a live production deployment.
