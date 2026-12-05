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

## Run the Docker workspace

Requires Docker Engine or Docker Desktop, Docker Compose 2.34+, Bash, and
Python 3. Copy `.env.example` to `.env` for Compose settings and credentials.
Keep optional secret entries in `.env` even when unused; leave their values
blank to disable GitHub integration or API metrics authentication. Compose
requires environment-backed secret names to be defined before it starts services.
Start the interactive developer menu from the repository root:

```sh
scripts/dev.sh
```

The home menu routes directly to **Docker management** or **Database
management**. Docker management builds and starts the platform, reports
service status, and follows logs. Database management opens a PostgreSQL shell
inside the Compose database container and provides migration status, history,
schema checks, a SQL preview, and a confirmation-protected upgrade.

Direct commands remain available for repeatable terminal workflows:

```sh
scripts/dev.sh up
scripts/db.sh psql
scripts/db.sh history
scripts/db.sh upgrade --yes
```

All application, database, and migration processes run in Docker. There is no
host-native FastAPI or Alembic startup path. The equivalent standard Compose
startup is:

```sh
docker compose up --detach --wait --build
```

PostgreSQL and Redis data live in Compose-managed volumes. Alembic completes
before the API starts. The API and OPA run without source or policy mounts. Use
`scripts/dev.sh up --api-only` to run the API without the Taskiq worker and
scheduler.

- API documentation at <http://127.0.0.1:8000/docs>
- Readiness at <http://127.0.0.1:8000/health/ready>

Stop local services with `scripts/dev.sh down`. This preserves PostgreSQL and
Redis data volumes.

## Services and configuration

FastAPI, the Taskiq worker, and the single Taskiq scheduler are separate Compose
services that use the same backend image. A regular `docker compose up` starts
the whole platform. The API receives database, backend and HTTP settings; the
worker receives the backend and broker settings needed for durable task
execution; the scheduler receives only shared broker settings. The webhook signing secret and authorized
repository owner are API-only. The GitHub token is worker-only. The API and
scheduler receive no Docker socket access. Redis persists its stream data on a
named volume. Compose uses its default project network because these services
need to communicate and no separate trust boundary is defined.

Resource provisioning requires `BACKEND_LOCAL_PROVIDER_ENABLED=true`, an
installation ID and the resource encryption key. The application Docker adapter
also uses an operator-approved image allowlist.

Runtime defaults live in Pydantic settings. Non-sensitive values can be set in
`.env` or the invoking environment, and credentials are mounted as service-scoped
Compose secrets. The backend image runs as UID/GID 10001, and Compose grants its
secret files to that identity. The release workflow publishes `compose.yaml`
alone because OCI artifacts cannot contain bind mounts. Its worker runs without
host Docker access; Docker-backed provider effects require a host-specific
Compose configuration supplied by the operator.

Run checks with:

```sh
uv run ruff check src migrations tests
uv run ruff format --check src migrations tests
uv run mypy src
uv run pytest -q tests/unit
```

Integration tests may require a disposable PostgreSQL database or Docker depending on the test. See [tests](tests/) and [CI](.github/workflows/ci.yml).

## Published stack

After a version is released, consumers can start it from an empty directory
with Docker Compose 2.34+, Python 3, and curl. Set `version` to an available
release tag and authenticate to GHCR first if the packages are private.

```sh
version=v1.0.0
project=devops-hub
curl --fail --silent --show-error --location \
  "https://raw.githubusercontent.com/Nicola-Ibrahim/Devops-Hub/${version}/.env.example" \
  --output .env.example
cp .env.example .env
# Fill required values, or inject them through the environment/secret provider.
docker compose --env-file .env --project-name "$project" \
  -f "oci://ghcr.io/nicola-ibrahim/developers-hub-stack:${version}" \
  up --detach --wait --pull always --no-build --yes
```

The versioned Compose OCI artifact references immutable image digests and
loads values from your local `.env` and the invoking environment. Keep the
file private and retain matching database credentials for the project volume. On a
machine with an existing checkout stack, stop it first to free port 8000
and choose a distinct project name for a separate database. Use the same
Compose arguments with `down` to stop the stack and preserve its data.
See [Docker's Compose OCI guide](https://docs.docker.com/compose/how-tos/oci-artifact/).

## Releases

Application CI runs on branch pushes and pull requests. It checks backend
code, database and Docker integration, authorization policies, local
development commands, and a packaged Compose startup. Terraform and Ansible
validation are outside this application workflow. A release uses a stable
`vMAJOR.MINOR.PATCH` tag on a commit already reviewed and merged into
protected `main`. Configure a repository tag ruleset to restrict creation,
updates and deletion of release tags to authorized maintainers. Configure
the `release` GitHub environment to allow release tags and require an
independent reviewer. Set `RELEASE_PUBLISH_ENABLED=true` when these protections
are in place.

The tag workflow reuses CI validation against the tagged commit, builds each
AMD64 and ARM64 API and OPA image once, and scans their immutable digests. It
publishes a candidate Compose OCI artifact, starts it from an empty working
directory using only registry content, then promotes the verified image
digests to the release version and publishes the final artifact. Publishing is
separate from deployment; AWS mirroring is currently disabled.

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
