# Transactions and Atomicity

[Architecture index](../README.md)

SQLAlchemy's AsyncSession supplies ORM change tracking and transactional persistence. `SqlAlchemyUnitOfWork` provides the infrastructure transaction boundary and cleanup. Ordinary actions are dispatched by the Module within this boundary.

## Shared session

```mermaid
---
config:
  theme: dark
---
flowchart TD
    M["Module"]
    subgraph ACTION["Scope.ACTION"]
        U["SqlAlchemyUnitOfWork"]
        D["Mediator"] --> H["Application Handler"]
        H --> R["Repository Adapter"]
        R --> S["Shared AsyncSession"]
        R -->|Resource operation when needed| O["Outbox Persistence Helper"]
        O --> S
        U -->|Begin / Commit / Rollback| S
    end
    M -->|Run transaction callback| U
    M -->|Dispatch inside callback| D
    S -->|SQL| DB[("PostgreSQL")]
    classDef transaction fill:#17342e,stroke:#4ade80,color:#f1f5f9
    class U,S transaction
```

Resource persistence currently invokes the outbox helper internally. All participating writes use the same session and transaction.

## Transaction completion

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant M as Module
    participant U as SqlAlchemyUnitOfWork
    participant H as Handler
    participant R as Repository
    participant DB as PostgreSQL
    M->>U: Run action callback
    U->>DB: Begin transaction
    U->>M: Invoke callback
    M->>H: Authorize and dispatch via Mediator
    H->>R: Persist changes
    R->>DB: SQL / Flush
    alt Operation succeeds
        H-->>M: Value
        M-->>U: Materialized result
        U->>DB: Commit
        U->>U: Close session
        U-->>M: Value
        M->>M: Result.ok(value)
    else Operation raises exception
        H-->>M: Exception
        M-->>U: Callback fails
        U->>DB: Rollback
        U->>U: Close session
        U-->>M: Re-raise failure
        M->>M: Result.fail if expected
    end
```

Unexpected failures propagate. SQLAlchemy failures are sanitized by the transaction manager or persistence adapters. A commit or cleanup failure is also possible; a successful commit cannot be undone by a subsequent cleanup failure.

## Multi-phase login

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as API
    participant M as IdentityModule
    participant H as LoginHandler
    participant U as UnitOfWork
    participant R as Identity Repositories
    participant DB as PostgreSQL
    API->>M: LoginCommand
    rect rgba(59,130,246,0.10)
        Note over M,DB: ACTION 1 — Credential read
        M->>U: Run read transaction
        U->>DB: Begin
        U->>M: Invoke callback
        M->>H: load_account
        H->>R: Read credentials
        R->>DB: Select account
        R-->>H: Credential snapshot
        H-->>M: Account
        M-->>U: Callback result
        U->>DB: Commit
        U->>U: Close session
        U-->>M: Account
        Note over M,H: No active database transaction
        M->>H: prepare_login
        H->>H: Verify password and rehash if needed
        H-->>M: Prepared login
    end
    rect rgba(34,197,94,0.10)
        Note over M,DB: ACTION 2 — Credential write
        M->>U: Run new write transaction
        U->>DB: Begin
        U->>M: Invoke callback
        M->>H: persist_login
        H->>R: Revalidate credential version and record attempt
        R->>DB: Lock and update account state
        H->>R: Persist session and security state on success
        R->>DB: Write changes
        opt Project selected
            H->>R: Validate and select project
        end
        H-->>M: LoginResult
        M-->>U: Callback result
        U->>DB: Commit
        U->>U: Close session
        U-->>M: LoginResult
    end
    M-->>API: Result.ok(LoginResult)
```

This is the successful login path. Each action resolves its own handler and session. The first action scope remains open during password verification, but its transaction has already completed and its session has been closed. Password changes also use separate read and write phases; password setup prepares the hash before opening its write transaction.

## Transaction boundaries

- Modules own ordinary action transaction completion; handlers do not receive a transaction manager or AsyncSession.
- Repositories may flush but must not independently commit an action.
- State, operations and required outbox records commit atomically.
- Separate actions cannot be rolled back as one transaction.
- Worker and relay persistence uses separate short transactions. External Docker effects do not run inside a long-lived state transaction.
- Current GitHub delivery calls can execute inside an action transaction; reducing that boundary is an architectural improvement, not implemented behavior.

Sources: [SQLAlchemy Session basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html) · [Transaction manager](../../src/shared/db/unit_of_work.py) · [IdentityModule](../../src/identity/infra/module.py)
