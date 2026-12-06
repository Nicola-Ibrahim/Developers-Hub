# Developers-Hub · Architecture deep dive

[← Project overview](../README.md)

Developers-Hub is a **DDD-inspired modular monolith** with a FastAPI control-plane API, separately running workers, and a shared PostgreSQL database. Its central concern is the boundary between **transactional control-plane state** and **long-running external effects**.

The [README](../README.md#architecture) contains the **C4 Level 1 system context** and **Level 2 container** diagrams. This document zooms into the API application (Level 3), then shows its database/worker lifecycle.

## C4 Level 3: Control-plane API components

*Components inside the FastAPI application container (not individually deployed services).*

```mermaid
flowchart TB
    Browser["Next.js dashboard<br/>HTTP client"]
    OPA["OPA policy service<br/>External to API process"]
    DB[("PostgreSQL<br/>External to API process")]

    subgraph API["FastAPI control-plane API · Python process"]
        Routes["HTTP routes and schemas<br/>Transport mapping and validation"]
        Identity["Identity module<br/>Accounts, credentials and sessions"]
        Platform["Platform module<br/>Projects, access, resources and delivery"]
        Dispatch["Typed module dispatch<br/>Command/query handler resolution"]
        Domain["Domain models and policies<br/>Invariants and state transitions"]
        Persistence["SQLAlchemy adapters<br/>Repositories and projections"]
        DI["Backend runtime<br/>Dishka providers and execution scopes"]
    end

    Browser -->|Requests| Routes
    Routes -->|Authenticates the caller| Identity
    Routes -->|Submits authorized inputs| Platform
    Identity -->|Resolves handlers| Dispatch
    Platform -->|Resolves handlers| Dispatch
    Platform -->|Enforces invariants| Domain
    Identity -->|Persists| Persistence
    Platform -->|Persists| Persistence
    Persistence -->|SQL| DB
    Identity -->|Evaluates account permissions| OPA
    Platform -->|Evaluates project permissions| OPA
    DI -.->|Resolves dependencies| Identity
    DI -.->|Resolves dependencies| Platform
    DI -.->|Provides transaction sessions| Persistence
```

Platform HTTP operations use Dishka `ACTION` scopes. Identity workflows such as login have their own transaction handling.

## Bounded-context responsibilities

| Context | Owns | In the code |
| --- | --- | --- |
| **Identity** | Users, credentials, API tokens, browser sessions, authentication and session security | [`src/identity/`](../src/identity/) |
| **Platform** | Projects, integrations, provider-backed delivery reads/actions, resource admission/leases and operations | [`src/hub/`](../src/hub/) |
| **HTTP API** | Request and response mapping, calls to Identity and Platform | [`src/api/`](../src/api/) |
| **Backend runtime** | Process lifecycle and assembly of context-owned Dishka providers | [`src/backend.py`](../src/backend.py) |

The two contexts share a PostgreSQL control-plane database. Their separation is primarily **code, ownership, and domain behavior**, not separate databases or deployments.

Platform is packaged directly as `hub` to avoid shadowing Python's standard
library `platform` module. Its domain is grouped by business responsibility:

| Domain slice | Owns |
| --- | --- |
| `projects` | Project identity, project membership roles, membership policy, environments |
| `integrations` | Provider connectors, connected repositories, repository access roles |
| `delivery` | GitHub Actions workflow runs and GitHub deployment records associated with connected repositories |
| `resource_management` | Resources, lifecycle transitions, operations, leases, capacity |

Project roles (`admin`, `developer`) are independent from repository roles
(`editor`, `viewer`). A project can have multiple connected repositories. A
connector stores its GitHub credential encrypted with the configured provider
credential key. GitLab and Argo CD are not implemented.

## Transaction model

### Ordinary API operations

```mermaid
sequenceDiagram
    participant Route as FastAPI route
    participant Host as Platform module
    participant Action as Dishka ACTION scope
    participant Handler as Application handler
    participant DB as PostgreSQL

    Route->>Host: Command / query
    Host->>Action: Create operation scope
    Action->>DB: Begin transaction
    Host->>DB: Revalidate authorization as required
    Action->>Handler: Resolve and execute
    Handler->>DB: Repository reads / writes
    Action->>DB: Commit or rollback
    Action-->>Route: Materialized result
```

The module owns each atomic Platform operation, and SQLAlchemy supplies the database transaction. A request can span multiple transactions.

For `POST /api/v1/projects/{project_id}/resources`, the API authenticates the credential through Identity before giving the authenticated principal to Platform. Platform locks and checks current project membership and evaluates provisioning permissions in the transaction that records the job. An already-authenticated request can finish recording the job if the credential is revoked mid-request. Cookie-authenticated writes verify CSRF through Identity before calling Platform. Delivery requests use the project connector and repository role before calling GitHub.

### Multi-phase work

Login, credential-file delivery, and infrastructure workers can require specialized boundaries. A successful first phase cannot be undone by rolling back a later phase, so these workflows rely on explicit state, idempotency, and compensating or recovery operations where applicable.

## Durable resource provisioning and provider delivery

```mermaid
flowchart LR
    Submit["API command<br/>Validate and accept"] --> Intent[("Durable operation<br/>PostgreSQL")]
    Intent --> Claim["Worker claim<br/>Short transaction"]
    Claim --> Effect["External Docker effect<br/>No database transaction"]
    Effect --> Result["Persist outcome<br/>Short transaction"]
    Result --> Intent
    Result --> Status["Authorized status query<br/>Dashboard"]
```

- **Resource worker:** creates, reconciles, renews, and removes approved local PostgreSQL resources.
- **Delivery API:** reads workflows, runs, logs, and deployments from GitHub Actions and delegates dispatch, retry, and cancel commands to GitHub. It does not own CI/CD execution.
- **Recovery:** durable job status, leases, claim tokens, retries, and provider-outcome reconciliation protect against interrupted operations.

**Current behavior:** operation progress is exposed through ordinary API reads. An SSE-based push channel is part of the intended evolution, **not an implemented capability in the reviewed revision**. Worker retry/recovery scheduling remains distinct from frontend progress delivery.

## Runtime and operational boundaries

- **API:** core Compose services for local development.
- **Workers:** independent processes, not automatically started by the core Compose stack.
- **PostgreSQL:** source of truth for control-plane resources, identities, and operation state; schema managed explicitly by Alembic.
- **OPA:** stable business-action policy decisions for Identity, projects, integrations, delivery, and resources; repository role checks also run in the integration repository.
- **Docker:** implemented local runtime provider; cloud provider support remains future work.
- **Terraform and Ansible:** supporting hosting/bootstrap infrastructure in [`infrastructure/`](../infrastructure/), not proof of an automated production deployment.

## Key source entry points

| Concern | Source |
| --- | --- |
| API assembly and routes | [`src/api/`](../src/api/) |
| Typed dispatch registry | [`src/shared/dispatch.py`](../src/shared/dispatch.py) |
| Platform HTTP transaction boundary | [`src/hub/infra/module.py`](../src/hub/infra/module.py) |
| Backend startup and dependency bindings | [`src/backend.py`](../src/backend.py) |
| Identity module dispatch | [`src/identity/infra/module.py`](../src/identity/infra/module.py) |
| Platform dependency bindings | [`src/hub/infra/providers.py`](../src/hub/infra/providers.py) |
| Resource worker | [`src/hub/infra/provisioning/workers/resource_tasks.py`](../src/hub/infra/provisioning/workers/resource_tasks.py) |
| GitHub REST adapter | [`src/hub/infra/github.py`](../src/hub/infra/github.py) |

*Diagrams document the architecture visible in the current repository; they do not constitute integration or production-readiness certification.*
