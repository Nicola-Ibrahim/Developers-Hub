# Transactions and Atomicity

[Architecture index](../README.md)

SQLAlchemy's AsyncSession supplies ORM change tracking and transactional persistence. Dishka owns ACTION-scoped session creation and cleanup. `SqlAlchemyUnitOfWork` owns only begin, commit, and rollback. Ordinary actions are dispatched by the Module within this boundary.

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

Resource persistence writes resource state, reservations, operations, idempotency records, and required outbox messages through the same session and transaction.

Account deactivation uses the same ACTION session across Identity and Hub. Identity first locks the user row. Hub then locks the user's project scope in stable project-ID order and returns active-administrator facts. Membership mutations use the same account-then-project lock order, so a concurrent membership grant either commits before deactivation validates the project scope or observes the account as inactive. Hub loads that user's administrator memberships, changes each `ProjectMembership` to the developer role, and persists the domain values. Session revocation and password-setup invalidation share this transaction. If any project would lose its last active administrator, the action is rejected before identity state changes.

## Transaction completion

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant M as Module
    participant U as SqlAlchemyUnitOfWork
    participant D as Dishka ACTION scope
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
        M-->>U: Result
        U->>DB: Commit
        U-->>M: Value
        M->>M: Result.ok(value)
    else Operation raises exception
        H-->>M: Exception
        M-->>U: Callback fails
        U->>DB: Rollback
        U-->>M: Re-raise failure
        M->>M: Result.fail if expected
    end
    Note over M,DB: Dishka closes the ACTION session when its scope exits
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
    participant M as IdentityFacade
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
        H->>R: Revalidate security version and record attempt
        R->>DB: Lock and update account state
        H->>R: Persist session and security state on success
        R->>DB: Write changes
        H-->>M: LoginResult
        M-->>U: Callback result
        U->>DB: Commit
        U-->>M: LoginResult
    end
    M-->>API: Result.ok(LoginResult)
```

This is the successful login path. The first ACTION reads the account and closes its transaction before password verification. The second ACTION rechecks the security version and persists the throttle outcome and session together. Project selection is managed by the client and is not stored in Identity sessions. Password changes also use separate read and write phases; password setup prepares the hash before opening its write transaction. Credential persistence changes only the password hash and security version, preserving profile changes made while hashing.

## Transaction boundaries

- Facades own ordinary action transaction completion; handlers do not receive a transaction manager or AsyncSession.
- Dishka owns ACTION-scoped AsyncSession cleanup, including failures before a transaction starts. The Unit of Work never closes the session.
- Repositories may flush but must not independently commit an action.
- State, operations and required outbox records commit atomically.
- Separate actions cannot be rolled back as one transaction.
- Hub authenticates through the public Identity contract before opening its transaction. Mutating Hub actions revalidate the session and security version after handler execution and before commit. The Identity and Hub transactions remain independent: if revocation commits after that final check, the already in-flight Hub action may still commit. New requests after revocation are rejected.
- Worker and relay persistence uses separate short transactions. External Docker effects do not run inside a long-lived state transaction.
- GitHub delivery and repository-discovery flows authorize and read connector credentials in one short ACTION. The ACTION scope closes before GitHub I/O. Flows that save provider-derived state open a second ACTION and recheck authorization before persistence. Revocation after an external request has started cannot undo that provider effect; local persistence is denied if revalidation fails.

Sources: [SQLAlchemy Session basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html) · [Transaction manager](../../src/shared/db/unit_of_work.py) · [IdentityFacade](../../src/identity/infra/facade.py)
