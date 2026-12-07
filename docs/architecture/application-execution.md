# Application Execution

[Architecture index](../README.md)

Modules return typed `Result` values, own ordinary action transactions, enforce authorization and dispatch through the Mediator. Handlers orchestrate use cases. The following sequences show ordinary Hub operations; administrative and multi-phase Identity paths differ.

## Command execution

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as FastAPI
    participant M as PlatformModule
    participant I as IdentityModule
    participant U as UnitOfWork
    participant O as OPA
    participant D as Mediator
    participant H as Handler
    participant E as Domain
    participant R as Repository
    participant DB as PostgreSQL
    API->>M: Execute command
    M->>I: Authenticate via RequestAuthenticator
    I->>DB: Verify credentials in Identity action
    I-->>M: Trusted identity via authenticator
    rect rgba(59,130,246,0.10)
        Note over M,DB: Independent Hub ACTION transaction
        M->>U: Run action callback
        U->>DB: Begin transaction
        U->>M: Execute callback
        M->>DB: Resolve trusted authorization facts
        M->>O: Evaluate policy
        O-->>M: Allow
        M->>D: Dispatch authorized command
        D->>H: Execute
        opt Existing aggregate needed
            H->>R: Load aggregate
            R->>DB: Read state
            R-->>H: Domain state
        end
        H->>E: Construct or invoke domain behavior
        E-->>H: Validated state
        H->>R: Persist changes
        R->>DB: SQL / Flush
        H-->>D: Value
        D-->>M: Value
        M-->>U: Callback result
        U->>DB: Commit
        U-->>M: Committed value
    end
    M-->>API: Result.ok(value)
```

This is a representative successful domain-driven database command, not a requirement that every command load an aggregate. Delivery commands may invoke GitHub directly.

## Query execution

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as FastAPI
    participant M as PlatformModule
    participant I as IdentityModule
    participant U as UnitOfWork
    participant O as OPA
    participant D as Mediator
    participant H as Query Handler
    participant R as Read Repository
    participant DB as PostgreSQL
    API->>M: Execute query
    M->>I: Authenticate via RequestAuthenticator
    I-->>M: Trusted identity via authenticator
    M->>U: Run action callback
    U->>DB: Begin transaction
    U->>M: Execute callback
    M->>DB: Resolve authorization facts
    M->>O: Evaluate policy
    O-->>M: Allow
    M->>D: Dispatch query
    D->>H: Execute
    H->>R: Retrieve projection
    R->>DB: Select data
    DB-->>R: Rows
    R-->>H: Read model
    H-->>D: Value
    D-->>M: Value
    M-->>U: Callback result
    U->>DB: Commit
    U-->>M: Value
    M-->>API: Result.ok(value)
```

Queries can retrieve projections without loading aggregates. Delivery queries may read from GitHub instead of PostgreSQL. Some security-related reads also update audit or session state.

## Domain-driven example — Lease renewal

```mermaid
---
config:
  theme: dark
---
flowchart TD
    M["PlatformModule"] -->|Authorized dispatch| H["RenewDatabaseLeaseHandler"]
    H --> L["Load lifecycle for update<br/>ResourceRepository"]
    L --> B["Read database time"]
    B --> E["ResourceLifecycle.renew"]
    E --> V{"Valid renewal?"}
    V -->|Yes| P["Repository.save_renewal"]
    P --> C["Commit via UnitOfWork"]
    V -->|No| X["Handler translates DomainError<br/>to PlatformRequestError"]
    X --> RB["Rollback via UnitOfWork"]
    C --> OK["Result.ok"]
    RB --> F["Result.fail"]
    classDef success fill:#17342e,stroke:#4ade80,color:#f1f5f9
    classDef failure fill:#33232a,stroke:#f87171,color:#f1f5f9
    class C,OK success
    class X,RB,F failure
```

The handler currently translates revision and lease errors. Direct propagation of domain exceptions is a design goal, not yet universal.

## Exception propagation

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as API
    participant M as Module
    participant U as UnitOfWork
    participant D as Mediator
    participant H as Handler
    participant E as Domain
    participant DB as PostgreSQL
    API->>M: Execute authorized operation
    M->>U: Run transaction callback
    U->>DB: Begin transaction
    U->>M: Execute callback
    M->>D: Dispatch
    D->>H: Execute
    H->>E: Invoke business behavior
    alt Successful operation
        E-->>H: Validated state
        H->>DB: Persist via repository
        H-->>D: Value
        D-->>M: Value
        M-->>U: Callback result
        U->>DB: Commit
        U-->>M: Value
        M-->>API: Result.ok(value)
    else Expected business failure
        E-->>H: Domain exception
        Note over H: Some handlers translate errors
        H-->>D: Exception
        D-->>M: Exception
        M-->>U: Callback fails
        U->>DB: Rollback
        U-->>M: Re-raise
        M-->>API: Result.fail(error)
        API->>API: Map to HTTP response
    else Unexpected exception
        H-->>D: Exception
        D-->>M: Exception
        M-->>U: Callback fails
        U->>DB: Rollback
        U-->>M: Re-raise
        M-->>API: Propagate exception
        API->>API: Server error handling
    end
```

Expected failures are converted to `Result.fail` after transaction rollback. Some adapters sanitize infrastructure errors. Handlers should not independently commit or construct generic Result wrappers.

Sources: [PlatformModule](../../src/hub/infra/module.py) · [IdentityModule](../../src/identity/infra/module.py) · [Mediator](../../src/shared/mediator/) · [Result](../../src/shared/result.py)
