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

Each command and query declares a typed `AuthorizationMetadata` value containing its stable action, resource kind, and dispatch mode. Handler discovery validates the metadata during module registration. An authorization denial returns `Result.fail` without handler execution. OPA failure also denies. ACTION-scoped repositories and the facts reader share one SQLAlchemy session. The Unit of Work commits or rolls back. Facades do not pass transaction adapters to handlers.

Expected Hub failures carry a stable error code and a semantic kind such as `not_found`, `conflict`, or `unavailable`. They contain no HTTP status. The API error boundary maps those kinds to the existing HTTP status and response contract. Unexpected programming errors remain unhandled by this mapping.

For mutating Hub requests, Identity validates the session and CSRF before dispatch. Hub then checks current membership, repository permissions, ownership, and resource existence inside its ACTION transaction. After the handler returns, Hub revalidates the session and security version through the Identity contract before committing. Identity and Hub transactions are independent; an operation that passes this final check is considered in flight and may complete if revocation commits in the remaining commit window. Later requests are rejected.

OPA supplies repository-list visibility as part of its decision: project administrators receive the full project scope, and developers receive only explicitly assigned repositories. The repository applies that scope in a project-scoped SQL query.

`GET /api/v1/projects/{project_id}/summary` is a composed read model for the frontend. It combines the project and environment projection, services visible to the current user with their verified active releases, and durable hosting-onboarding progress. The query stays read-only and project-scoped; each repository supplies its own projection rather than the handler rebuilding aggregates.

## External GitHub operation

GitHub-backed delivery and repository-discovery operations first authorize the request and load connector credentials in a short ACTION transaction. The ACTION scope closes before the provider call. Operations that persist provider-derived state open a new ACTION, recheck authorization, and persist the validated result. Mutating requests revalidate the browser session before provider I/O and again before local persistence. A provider effect already in flight may finish after a later revocation; new requests and not-yet-started local persistence are denied.

Repository discovery loads the installation repository list once and checks the authorizing GitHub user’s current write permission in bounded batches. It compares GitHub’s stable numeric user ID as well as the login before association. GitHub’s user-authorized installation repository endpoint returns each repository’s permissions, but it requires a GitHub App user access token. Those tokens expire after eight hours by default and require refresh-token lifecycle management for continued use. Ownlayer does not persist user or refresh tokens; it keeps installation credentials and performs current permission checks with them. The final association revalidates the connector and repository under the ACTION transaction.

```mermaid
sequenceDiagram
    participant H as HubFacade
    participant I as IdentityFacade
    participant U as Unit of Work
    participant F as Authorization facts reader
    participant O as OPA
    participant DB as PostgreSQL
    participant G as GitHub
    H->>I: Authenticate browser session
    H->>U: Begin short ACTION
    H->>F: Resolve project and repository facts
    F->>DB: Read permissions and connector credential
    H->>O: Decide requested action
    O-->>H: Allow
    H->>U: Commit and close ACTION scope
    H->>I: Revalidate mutation session
    H->>G: Execute provider request outside transaction
    opt Persist provider-derived local state
        H->>I: Revalidate before persistence
        H->>U: Begin new ACTION
        H->>O: Recheck authorization
        H->>DB: Persist connected repository or connector
        H->>U: Commit
    end
```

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

Login and password changes use short transaction phases because password verification and hashing are expensive. Login persists throttling and lockout state before returning a rejected outcome. Before persistence, Identity re-reads and locks the account state and compares security versions. Password changes revalidate the session and account version before saving credentials. GitHub calls and worker provider execution happen outside application transactions.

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

State and required outbox records are atomic. Workers claim, execute external effects without an open database transaction, then persist progress and recovery state in short transactions. Expiration sweeping runs on its own scheduled worker task rather than before each operation.

Sources: [HubFacade](../../src/hub/infra/facade.py) · [IdentityFacade](../../src/identity/infra/facade.py) · [Mediator](../../src/shared/mediator/) · [Unit of Work](../../src/shared/db/unit_of_work.py)
