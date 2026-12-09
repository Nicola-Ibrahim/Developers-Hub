# Application Execution

[Architecture index](../README.md)

Facades own application execution boundaries and return `Result`. The Mediator selects a registered command or query handler. Handlers orchestrate use cases; domain objects enforce business behavior; repositories persist or retrieve state. Query handlers can read projections directly.

## Protected Hub command

```mermaid
sequenceDiagram
    participant API as FastAPI
    participant H as HubFacade
    participant I as IdentityFacade
    participant U as Unit of Work
    participant F as Authorization facts reader
    participant O as OPA
    participant M as Mediator
    participant Handler
    participant Domain
    participant Repo as Repository
    participant DB as PostgreSQL
    API->>H: Typed command and browser credentials
    H->>I: Authenticate browser session
    I->>DB: Verify JWT and database session, validate CSRF
    I-->>H: Minimal authenticated principal
    H->>U: Open ACTION transaction
    H->>F: Resolve current membership, ownership and repository access
    F->>DB: Read trusted facts using ACTION session
    H->>O: Evaluate stable message action
    O-->>H: Allow
    H->>M: Dispatch authorized command
    M->>Handler: Execute command
    Handler->>Repo: Load or construct domain state
    Repo->>DB: Query / persist
    Handler->>Domain: Apply business behavior
    Domain-->>Handler: Validated state
    Handler->>Repo: Save state and required outbox records
    Handler-->>M: Typed result
    M-->>H: Typed result
    H->>U: Commit
    H-->>API: Result.ok(value)
```

An authorization denial returns `Result.fail` without handler execution. OPA failure also denies. ACTION-scoped repositories and the facts reader share one SQLAlchemy session. The Unit of Work commits or rolls back. Facades do not pass transaction adapters to handlers.

## Protected query

```mermaid
sequenceDiagram
    participant API as FastAPI
    participant H as HubFacade
    participant I as IdentityFacade
    participant F as Facts reader
    participant O as OPA
    participant M as Mediator
    participant Handler
    participant Repo as Read repository
    participant DB as PostgreSQL
    API->>H: Typed query and browser credentials
    H->>I: Authenticate browser session
    I-->>H: Minimal authenticated principal
    H->>F: Resolve current trusted facts
    F->>DB: Scoped authorization reads
    H->>O: Evaluate stable message action
    O-->>H: Allow
    H->>M: Dispatch query
    M->>Handler: Execute query
    Handler->>Repo: Retrieve projection
    Repo->>DB: Scoped SELECT
    DB-->>Repo: Rows
    Repo-->>Handler: Read model
    Handler-->>H: Typed result
    H-->>API: Result.ok(value)
```

## Login and password changes

Login and password changes use short transaction phases because password verification and hashing are expensive. Login persists throttling and lockout state before returning a rejected outcome. Before persistence, Identity re-reads and locks the account state and compares credential versions. Password changes revalidate the session and account version before saving credentials. External provider calls and worker execution never hold an application transaction open.

## Durable resource operations

```mermaid
flowchart LR
    Request["Resource command"] --> Handler["Application handler"]
    Handler --> Domain["Resource lifecycle and admission"]
    Handler --> DB["Resource + reservation + operation"]
    Handler --> Outbox["Transactional outbox"]
    DB -->|same transaction| UOW["ACTION Unit of Work commit"]
    Outbox --> UOW
    UOW --> Relay["Taskiq outbox relay"]
    Relay --> Worker["Resource worker"]
    Worker --> Provider["Infrastructure provider"]
    Worker -->|short independent transactions| DB
```

State and required outbox records are atomic. Workers claim, execute external effects without an open database transaction, then persist progress and recovery state in short transactions.

Sources: [HubFacade](../../src/hub/infra/facade.py) · [IdentityFacade](../../src/identity/infra/facade.py) · [Mediator](../../src/shared/mediator/) · [Unit of Work](../../src/shared/db/unit_of_work.py)
