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

Requires Docker Engine or Docker Desktop, Docker Compose 2.34+, and Python 3.

From the repository root, `scripts/dev.sh up` initializes private credentials
and builds the API and OPA images from the current checkout before starting
the stack. The canonical `compose.yaml` contains image references only and
uses `pull_policy: missing`; the development script owns local image builds.
PostgreSQL stores data in `devops-hub_control_plane_data`. Alembic completes
before the API starts. The API and OPA run without source or policy mounts.

- API documentation at <http://127.0.0.1:8000/docs>
- Readiness at <http://127.0.0.1:8000/health/ready>

Stop local services with `scripts/dev.sh down`. This preserves the PostgreSQL volume.

## Development

For host-native API development, install Python 3.12+ and uv, configure the local database and OPA endpoints, and start from the repository root:

```sh
uv sync --frozen --python 3.12
scripts/db.sh host upgrade
scripts/dev.sh backend
```

Workers use the optional Compose `workers` profile, or can run as native
processes with host-accessible PostgreSQL and OPA:

```sh
uv run python -m devops_platform.infra.provisioning.workers.resource_worker
uv run python -m devops_platform.infra.provisioning.workers.application_worker
```

The local Docker providers require a reachable Unix socket specified by
`BACKEND_DOCKER_URL`. Compose leaves the Docker socket unmounted. If you
intentionally grant Docker access to a container, pass it to the worker only
and give the worker process permission to use it. Resource provisioning
requires `BACKEND_LOCAL_PROVIDER_ENABLED=true`, an installation ID and the
resource encryption key. The application Docker adapter also uses an
operator-approved image allowlist.

Runtime configuration is separated by owner: `DATABASE_*` configures the
database connection, `BACKEND_*` configures backend services and workers, and
`API_*` configures HTTP behavior. The API and workers receive only the settings
they need through Compose.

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
  "https://raw.githubusercontent.com/Nicola-Ibrahim/Devops-Hub/${version}/scripts/helpers/init_env.py" \
  --output init_env.py
python3 init_env.py . --project-name "$project"
docker compose --env-file .env --project-name "$project" \
  -f "oci://ghcr.io/nicola-ibrahim/developers-hub-stack:${version}" up -d --wait
```

The versioned Compose OCI artifact references immutable image digests and
loads credentials from your local `.env`. Keep that file private and retain
it for the lifetime of the project volume. The initializer refuses to
generate replacement credentials when the volume already exists. On a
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
AMD64 and ARM64 API and OPA image once, scans the immutable image digests,
then adds matching release tags and publishes the Compose application with
Docker Compose's native OCI publisher. This pins image references to digests
without rebuilding them. Publishing is separate from deployment.

ECR publishing is optional. The existing Terraform publish role trusts
`refs/heads/main`, so it cannot authorize the tag job in the protected
`release` environment. Review a narrowly scoped trust policy for
`repo:OWNER/REPOSITORY:environment:release` before setting
`AWS_ECR_TAG_RELEASE_ENABLED=true` and configuring the AWS publishing
variables. The mirror copies the already scanned API manifest and does not
build it again. AWS trust changes are intentionally not included here.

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
