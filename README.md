# Developers-Hub

Developers-Hub is a project-centric internal developer platform. It provides identity and access management, project and repository authorization, provider connectors, and durable infrastructure resources through a Python modular monolith.

**Stack:** Python 3.12 · FastAPI · PostgreSQL · SQLAlchemy · Dishka · Docker · Open Policy Agent

## Capabilities

- **Identity:** accounts, browser sessions, API tokens, project roles, and authorization.
- **Projects:** project metadata, environments, administrator invariants, and project membership.
- **Integrations:** project-owned GitHub connectors, multiple connected repositories, and per-repository editor/viewer access.
- **Delivery:** workflow runs and deployment status are read from GitHub Actions and GitHub Deployments; CI/CD execution remains with the provider.
- **Resource management:** temporary PostgreSQL resources, quotas, leases, operations, transactional outbox, and durable workers.

## Architecture

Identity and Platform are bounded contexts in one API application. The backend runtime assembles their modules and dependency containers. Separate workers execute durable resource provisioning operations.

![Developers-Hub system context](docs/c4/system-context.svg)

[Editable system context](docs/c4/system-context.drawio) · [Container view](docs/c4/containers.svg) · [Editable container view](docs/c4/containers.drawio) · [Architecture details](docs/architecture.md) · [Diagram index](docs/README.md)

The frontend is an external system that consumes the API. Its source and deployment are maintained outside this repository.

## Run the Docker workspace

Requires Docker Engine or Docker Desktop, Docker Compose v5.8.1, Bash, Python 3,
and the Doppler CLI. Log in with `doppler login` and configure the project once
with `doppler setup --config dev`. The developer CLI selects the `dev` config
and disables Compose `.env` loading for every operation. Pydantic reads
Doppler-injected process values directly. Optional integration credentials can
be omitted or left empty to disable those integrations.
Start the interactive developer menu from the repository root:

```sh
scripts/dev.sh
```

The first interactive Docker or database action starts the Doppler login flow
if the CLI has no authenticated token. Noninteractive commands stop and ask
you to run `doppler login` explicitly.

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
host-native FastAPI or Alembic startup path. Build and start from the source
checkout with:

```sh
doppler run -- docker compose up -d --wait --build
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
services that use the same backend image. The developer CLI starts the whole
platform through Doppler. The API receives database, backend and HTTP settings; the
worker receives the backend and broker settings needed for durable resource
execution; the scheduler receives only shared broker settings. GitHub credentials
are encrypted on their project connector and used for provider requests. The API and
scheduler receive no Docker socket access. Redis persists its stream data on a
named volume. Compose uses its default project network because these services
need to communicate and no separate trust boundary is defined.

Resource provisioning requires `BACKEND_LOCAL_PROVIDER_ENABLED=true`, an
installation ID and the resource encryption key. GitHub connector storage uses
the optional `BACKEND_PROVIDER_CREDENTIAL_KEY` and key ID, supplied to the API
only; connectors remain disabled until these are configured.

Pydantic settings validate process values supplied by Doppler. Compose forwards
each setting only to the services that need it and contains no application
values. Database credentials, backend settings,
API settings, and Taskiq settings are provided explicitly; optional integration
credentials can be empty. The backend image runs as UID/GID 10001. The single Compose file
contains local build targets and is also published to OCI; OCI consumers use
the pinned image digests with `--no-build`. The published stack has no source
bind mounts or Docker socket access. Docker-backed provider effects require
host-specific configuration supplied by the operator.

Doppler credentials are passed as container environment variables, so users
with Docker daemon access can inspect them. Restrict Doppler and Docker access
to trusted developers.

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
with Docker Compose v5.8.1. Set `version` to an available release tag and
authenticate to GHCR first if the packages are private. Doppler must provide
`POSTGRES_PASSWORD`, `DATABASE_URL`,
and `BACKEND_TOKEN_PEPPER`. Use the same username, password, and database in
`DATABASE_URL` that you provide to PostgreSQL.

```sh
version=v1.0.0
project=devops-hub
doppler run -- docker compose --project-name "$project" \
  --project-directory "$PWD" \
  -f "oci://ghcr.io/nicola-ibrahim/developers-hub-stack:${version}" \
  up --detach --wait --pull always --no-build --yes
```

The versioned Compose OCI artifact references immutable image digests. Doppler
injects values into Compose at runtime. Keep the same database credentials for
the project volume. On a
machine with an existing checkout stack, stop it first to free port 8000
and choose a distinct project name for a separate database. Use the same
Compose arguments with `down` to stop the stack and preserve its data.
See [Docker's Compose OCI guide](https://docs.docker.com/compose/how-tos/oci-artifact/).
GitHub Actions secrets are available only inside workflows that explicitly map
them; they are not included in the OCI artifact. A consumer workflow must map
its secrets to runtime variables when starting the stack.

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
directory without backend source using only registry content, then promotes
the verified image digests and copies the exact tested Compose artifact to the
release tag. Publishing is separate from deployment; AWS mirroring is currently
disabled.

## Repository map

| Path | Responsibility |
| --- | --- |
| `src/api/` | FastAPI routes and transport schemas |
| `src/identity/` | Identity bounded context |
| `src/hub/` | Platform bounded context, including provisioning and delivery adapters |
| `src/shared/` | Cross-context technical primitives |
| `src/backend.py` | Backend runtime lifecycle and dependency assembly |
| `tests/` | Unit, integration, and acceptance coverage |
| `migrations/` | Alembic migration history |
| `infrastructure/` | Hosting and operations, local AWS Emulator, Terraform, OPA, Ansible, and monitoring |
| `scripts/` | Local developer tooling |
| `docs/` | Architecture documentation and diagrams |

Platform workers use durable operation records and preserve resource identity through scoped ownership labels and reconciliation. Terraform state and production hosting configuration remain separate from local emulator state. The [infrastructure guide](infrastructure/README.md) documents operational boundaries.

## Status

This repository is an actively evolving backend and platform engineering project. Local Docker provisioning is implemented. Production cloud provisioning and SSE progress streaming are not part of the current application behavior. Hosting Terraform describes an optional target and does not indicate a live production deployment.
