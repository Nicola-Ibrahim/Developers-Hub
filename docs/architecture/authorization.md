# Authentication and Authorization

[Architecture index](../README.md)

The Module is the Policy Enforcement Point (PEP). OPA is the Policy Decision Point (PDP). FastAPI extracts credentials and translates application failures into HTTP responses.

## Authorization architecture

```mermaid
---
config:
  theme: dark
---
flowchart TD
    API["FastAPI Endpoint"] --> M["PlatformModule — PEP"]
    M --> A["RequestAuthenticator"] --> I["IdentityModule"]
    I -->|Verify credentials| DB[("PostgreSQL")]
    I -.->|Trusted identity via authenticator| M
    subgraph Action["Hub ACTION transaction"]
        F["Resolve target and trusted facts"]
        Check{"Local prerequisites satisfied?"}
        Evaluate["Module requests policy decision"]
        Decision{"Module enforces decision"}
        D["Mediator"] --> H["Handler"]
        Failure["Raise expected failure"]
        F --> Check
        Check -->|Yes| Evaluate
        Check -->|No| Failure
        Evaluate --> Decision
        Decision -->|Allow| D
        Decision -->|Deny or unavailable| Failure
    end
    OPA["OPA — PDP"]
    Policy["Rego Policies"] -.->|Defines policy| OPA
    M --> F
    F -->|Membership, ownership and roles| DB
    Evaluate <-->|AuthorizationRequest / decision| OPA
    H -->|Successful callback| Commit["Commit"]
    Failure --> Rollback["Rollback"]
    Commit --> OK["Result.ok"]
    Rollback --> Error["Result.fail"]
    classDef boundary fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    classDef failure fill:#33232a,stroke:#f87171,color:#f1f5f9
    class M,OPA boundary
    class Failure,Rollback,Error failure
```

The diagram shows an ordinary authenticated project operation. Missing or invalid authentication fails before the Hub transaction. Missing targets, membership and incompatible project restrictions may be rejected before OPA is called.

## Authorization sequence

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as FastAPI
    participant M as PlatformModule
    participant A as RequestAuthenticator
    participant I as IdentityModule
    participant U as UnitOfWork
    participant DB as PostgreSQL
    participant O as OPA
    participant D as Mediator
    API->>M: Command or query
    M->>A: Authenticate request credentials
    A->>I: Authenticate token or browser session
    I->>DB: Verify credentials in Identity action
    alt Authentication rejected
        I-->>A: Failed Result
        A-->>M: AuthenticationRequired
        M-->>API: Result.fail
        API->>API: Map to HTTP 401
    else Authenticated
        I-->>A: Principal
        A-->>M: TrustedIdentity
        M->>U: Run action callback
        U->>DB: Begin transaction
        U->>M: Execute callback
        M->>DB: Resolve target, membership and ownership
        Note over M,DB: Repository role loaded for delivery when applicable
        alt Prerequisites rejected
            M-->>U: Raise expected failure
            U->>DB: Rollback
            U-->>M: Re-raise
            M-->>API: Result.fail
        else Prerequisites satisfied
            M->>O: Evaluate stable business action
            alt Allowed and operation succeeds
                O-->>M: Allow
                M->>D: Dispatch authorized message
                D-->>M: Value
                M-->>U: Callback result
                U->>DB: Commit
                U-->>M: Committed value
                M-->>API: Result.ok
            else Denied or evaluation fails
                O-->>M: Denial or evaluation error
                M-->>U: Raise authorization failure
                U->>DB: Rollback
                U-->>M: Re-raise
                M-->>API: Result.fail
                API->>API: HTTP 403, concealed 404 or 503
            end
        end
    end
```

Trusted actor and project identifiers are supplied to dispatch by the Module. API-token project restrictions and browser credentials (including applicable CSRF checks) are enforced. Internal project-registration and first-admin commands use a separate system authorization path.

## Project and repository roles

```mermaid
---
config:
  theme: dark
---
flowchart TD
    User["User"] --> Membership["Project Membership"]
    Membership --> Project["Project"]
    Membership --> PR["Role: admin or developer"]
    Project -->|Contains| Repository["Connected Repository"]
    User --> Access["Repository Access"]
    Access --> Repository
    Access --> RR["Role: editor or viewer"]
```

Project administrators can manage connected repositories for their project. Developers need an explicit repository role: `viewer` for reads and `editor` for writes. These roles govern access through Developers-Hub, not GitHub account permissions. Project membership and repository access are distinct relationships. The Module resolves the current repository role under a shared lock before policy evaluation; repository reads remain project scoped.

The current code uses several expected authorization error types, including `CatalogForbidden` and `PlatformRequestError`. Consolidating these into a consistent, transport-independent error hierarchy is a design goal. OPA unavailability must fail closed.

Sources: [PlatformModule](../../src/hub/infra/module.py) · [Identity request authenticator](../../src/identity/infra/request_authenticator.py) · [Policy files](../../infrastructure/policies/) · [OPA documentation](https://www.openpolicyagent.org/docs/)
