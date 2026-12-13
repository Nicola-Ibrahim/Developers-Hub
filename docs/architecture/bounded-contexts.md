# Bounded Contexts

[Architecture index](../README.md)

Identity and Hub are logical bounded contexts in one API application and share the control-plane database.

## Context map

```mermaid
flowchart TB
    API["FastAPI endpoints"]
    subgraph Identity["Identity bounded context"]
        IF["IdentityFacade"]
        Accounts["Accounts and credentials"]
        Auth["Login and browser sessions"]
        Profile["Profile"]
        IF --> Accounts
        IF --> Auth
        IF --> Profile
    end
    subgraph Hub["Hub bounded context"]
        HF["HubFacade"]
        Projects["Projects"]
        Integrations["Provider and repository integrations"]
        Delivery["Builds, managed deployments and external delivery status"]
        Environments["Environment instances and previews"]
        Resources["Resource management"]
        HF --> Projects
        HF --> Integrations
        HF --> Delivery
        HF --> Environments
        HF --> Resources
    end
    API --> IF
    API --> HF
    HF -->|"IdentityFacade contract: validate browser session"| IF
    HF -->|"trusted facts and stable action"| OPA["OPA policy decision point"]
```

Hub uses Identity's public `IdentityFacade` contract to authenticate browser requests. Identity returns only the authenticated user and session identifiers. Hub reads project membership, repository access, ownership, and resource state from trusted database records inside the ACTION scope, then asks OPA before dispatching a protected operation.

| Area | Responsibility |
| --- | --- |
| Accounts | User lifecycle and credentials |
| Authentication | Password verification and browser session creation |
| Sessions | Browser session lifecycle and CSRF validation |
| Profile | User profile |
| Projects | Project metadata, environments and membership |
| Integrations | Provider connectors, repositories, repository access and source-control discovery |
| Delivery | Immutable source revisions, Hub-managed image builds and deployments, and externally managed CI/CD workflow/deployment monitoring |
| Environments | Environment definitions and instances, preview lifecycle, dependency readiness, lifetime and coordinated cleanup |
| Resource management | Temporary database and virtual-machine resources, quotas, leases and durable operations |

There is no personal API token subsystem. Browser authentication uses a signed session cookie backed by a server-side session row. GitHub connector credentials and resource connection secrets are integration data, not user bearer tokens. Disconnecting a GitHub connector clears its encrypted credential while retaining connector and repository identities needed by delivery history. Reauthorizing the same provider account reactivates that connector.

GitHub connector credentials support both existing access tokens and GitHub App installations. App mode stores an encrypted installation reference and creates short-lived installation tokens in the infrastructure adapter; the App ID and RSA private key are optional paired runtime settings shared by API and worker processes. Installation-scoped repository discovery uses GitHub's installation repository endpoint, so discovery is limited to repositories granted to that installation. Legacy encrypted token rows remain readable.

Repository delivery reads include branch heads, pull requests, and individual pull request details. A requested branch or tag can be resolved to a validated immutable Git commit SHA. `GetSourceArchiveQuery` retrieves the exact SHA-pinned ZIP through the connected repository credential and the `delivery.source_archives.get` OPA action. The adapter bounds download and expanded sizes and rejects traversal paths and non-regular files before returning bytes. Hub-managed builds have request, retry, cancellation, progress, durable worker, isolated builder, and immutable registry artifact paths. The similarly named provider deployments are GitHub records and use the explicit `delivery.provider_deployments.*` authorization actions. Hub-managed `Deployment` and `EnvironmentInstance` lifecycle state has project-scoped persistence, environment-instance list/get APIs, and repository-scoped managed-deployment list/get APIs. Deployment requests enqueue generation-fenced worker execution; a configured Docker runtime deploys digest-pinned images on an internal network behind operator-managed HTTPS ingress, revalidates the running container sandbox and network isolation during health checks, and retires superseded generations. Environment cleanup coordinates resource and deployment deletion through durable workers, and endpoints are exposed only after health status is ready. A preview request creates an exact-commit build, may provision one catalog-approved PostgreSQL dependency, and may include a validated deployment plan. When a plan is included, build success and dependency readiness converge through a stable transactional-outbox handoff that creates and schedules the managed deployment once; build-only previews remain supported. Runtime database credentials are resolved from the ready, project/environment-associated resource at deployment time and passed only to the workload container. The project and repository scoped managed-deployment logs endpoint returns the current generation’s sanitized, bounded 64 KiB output tail; logs are persisted separately and atomically with a fenced deployment transition, and a new generation supersedes older output. Provider behavior is covered by unit and mocked-adapter tests; remote Docker, registry, and ingress behavior has not been verified against live infrastructure.

Deleting one managed deployment without deleting its whole environment instance marks that instance failed and clears its deployment readiness in the same transaction. The deployment worker then removes the provider workload durably; resources remain associated until explicit environment cleanup or expiration.

## Layer responsibilities

```mermaid
flowchart TD
    API["Presentation: FastAPI"] --> Facade["Module / Facade: authentication, OPA, transaction boundary"]
    Facade --> Mediator["Mediator"] --> Handler["Application handler"]
    Handler --> Domain["Domain behavior and invariants"]
    Handler --> Ports["Repository and provider contracts"]
    Adapters["Infrastructure adapters"] -.->|"implement"| Ports
    Adapters --> DB[("PostgreSQL")]
    Facade --> OPA["OPA"]
```

Sources: [Identity](../../src/identity/) · [Hub](../../src/hub/) · [Shared authorization](../../src/shared/authorization/)
