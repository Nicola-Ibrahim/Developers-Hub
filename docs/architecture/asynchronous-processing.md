# Asynchronous Processing

[Architecture index](../README.md)

Temporary database provisioning uses durable operation records and a transactional outbox. Redis transports tasks; PostgreSQL remains the source of truth for operation state.

## Atomic resource acceptance

```mermaid
---
config:
  theme: dark
---
flowchart TB
    API["FastAPI"] --> M["HubFacade"] --> D["Mediator"] --> H["RequestTemporaryDatabaseHandler"]
    H -->|Construct aggregate| Domain["ResourceLifecycle"]
    H -->|Accept request| R["SQLAlchemyResourceRepository"]
    R -->|Enqueue resource operation| O["Outbox Helper"]
    subgraph TX["Single PostgreSQL Transaction"]
        Resource[("Resource")]
        Operation[("Operation")]
        Reservation[("Reservation")]
        Idempotency[("Idempotency Record")]
        Outbox[("Outbox Message")]
    end
    R --> Resource
    R --> Operation
    R --> Reservation
    R --> Idempotency
    O --> Outbox
    M -.->|Controls commit or rollback| TX
    classDef transaction fill:#17342e,stroke:#4ade80,color:#f1f5f9
    class Resource,Operation,Reservation,Idempotency,Outbox transaction
```

The repository locks quota rows and reads current reservations into `ResourceAdmission`. The handler applies the domain capacity invariant while those locks remain held in the Module transaction, then coordinates acceptance through the repository. Resource operation claims, heartbeats, completion, cancellation, retry eligibility, and lifecycle transitions are represented by domain behavior and persisted in short worker transactions. The action atomically saves the resource, operation, reservation, idempotency record, and required outbox message.

## Resource request sequence

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as API
    participant M as HubFacade
    participant U as UnitOfWork
    participant H as Request Handler
    participant E as ResourceLifecycle
    participant R as ResourceRepository
    participant O as Outbox Helper
    participant DB as PostgreSQL
    API->>M: Request temporary database
    M->>M: Authenticate through Identity
    M->>U: Run action callback
    U->>DB: Begin transaction
    U->>M: Execute callback
    M->>M: Resolve facts and evaluate OPA
    M->>H: Dispatch via Mediator
    H->>R: Check idempotency
    R->>DB: Find previous request
    alt Existing matching request
        R-->>H: Existing operation
        H-->>M: Existing acceptance result
    else New request
        H->>E: Construct resource lifecycle
        E-->>H: Validated resource
        H->>R: lock_admission
        R->>DB: Lock quota rows and load usage snapshot
        R-->>H: Locked ResourceAdmission facts
        H->>E: Apply capacity policy
        H->>R: accept_database_request
        R->>DB: Persist resource and operation
        R->>DB: Persist reservation and operation state
        R->>DB: Persist idempotency record
        R->>O: Enqueue resource operation
        O->>DB: Insert outbox message
        R-->>H: Accepted operation
        H-->>M: Acceptance result
    end
    M-->>U: Callback result
    U->>DB: Commit
    U-->>M: Committed result
    M-->>API: Result.ok(accepted)
```

Conflicting idempotency keys, admission failures and other expected errors abort the transaction. A matching request may be returned on the second idempotency check as well.

## Outbox and Taskiq topology

```mermaid
---
config:
  theme: dark
---
flowchart TB
    API["Control Plane API"]
    subgraph DB["PostgreSQL"]
        Resource[("Resources")]
        Operation[("Operations")]
        Outbox[("Outbox Messages")]
    end
    API -->|Atomic acceptance transaction| DB
    Scheduler["Taskiq Scheduler"] -->|Periodic tasks| Redis[("Redis Task Broker")]
    subgraph Worker["Taskiq Worker Process"]
        Relay["Outbox Relay Task"]
        Executor["Resource Operation Task"]
        Recovery["Recovery Task"]
    end
    Redis -->|Relay task| Relay
    Redis -->|Recovery task| Recovery
    Relay -->|Claim committed messages| Outbox
    Relay -->|Publish resource operation| Redis
    Redis -->|Operation ID| Executor
    Executor -->|Claim and validate| Operation
    Executor -->|Provision / Inspect / Delete| Docker["Docker Provider"]
    Executor -->|Persist outcome| DB
    Recovery -->|Find recoverable operations| Operation
    Recovery -->|Rearm messages| Outbox
    classDef service fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    class Relay,Executor,Recovery,Scheduler service
```

The relay is a task inside the worker runtime, not a separately deployed relay service. The scheduler triggers periodic relay and recovery tasks.

## Outbox relay

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant S as Taskiq Scheduler
    participant B as Redis
    participant R as Outbox Relay Task
    participant DB as PostgreSQL
    S->>B: Enqueue periodic relay task
    B->>R: Deliver relay task
    rect rgba(59,130,246,0.10)
        R->>DB: Begin claim transaction
        R->>DB: Claim due messages with row locks
        R->>DB: Commit claims and release row locks
    end
    R->>B: Publish resource operation
    alt Publication succeeds
        B-->>R: Publication completes
        R->>DB: Mark published in short transaction
    else Publication fails
        R->>DB: Reset pending with retry delay
    end
```

Publication and delivery may occur more than once. Claim tokens, leases and operation identity support safe retries; they do not provide exactly-once delivery.

## Resource worker execution

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant B as Redis
    participant W as ResourceWorkerHandler
    participant Q as ProvisioningQueue
    participant S as ExpirationSweep task
    participant G as EffectGuard
    participant DB as PostgreSQL
    participant P as Docker Provider
    S->>Q: Find expired resources and persist deletion intents
    Q->>DB: Short sweep transaction
    B->>W: Resource operation ID via Taskiq task
    W->>Q: Claim operation
    Q->>DB: Short persistence transactions
    Q-->>W: Job or no eligible operation
    alt Job claimed
        par Provider effect
            W->>G: Acquire resource effect guard
            G->>DB: Acquire advisory lock
            alt Guard acquired and job valid
                W->>Q: Revalidate claim token and generation
                Q->>DB: Short transaction
                W->>P: Provision, inspect or delete
                P-->>W: Provider outcome
                W->>Q: Persist ready or deleted outcome
                Q->>DB: Short transaction
            else Guard unavailable or provider failure
                Note over W,Q: ProviderFailure is handled by worker
            end
            W->>G: Exit guard context
            G->>DB: Release advisory lock if acquired
            opt ProviderFailure raised
                W->>Q: Record failure and retry state
                Q->>DB: Short transaction
            end
        and Lease heartbeat
            loop While processing
                W->>Q: Renew claim heartbeat
                Q->>DB: Short transaction
            end
        end
        W->>W: Stop heartbeat
    else No eligible operation
        W->>W: Return without provider execution
    end
```

If a claimed operation becomes invalid, the worker skips the provider effect. The guard holds a PostgreSQL connection for its advisory lock, but does not keep a long-running state-update transaction open. Recovery tasks handle interrupted operations. Claims, generation checks and verified provider cleanup protect state transitions.

Expiration sweeping is a separate scheduled Taskiq operation. It is not run before individual resource operations. The persistence adapter owns the short transactions and locking required for claims and state updates; `ResourceLifecycle` and `ResourceOperation` own allowed lifecycle changes, deletion plans, retry timing, and reconciliation eligibility.

## Resource lifecycle

```mermaid
---
config:
  theme: dark
---
stateDiagram-v2
    [*] --> Pending
    Pending --> Provisioning
    Pending --> Failed
    Pending --> Deleting
    Provisioning --> Ready
    Provisioning --> Failed
    Provisioning --> Deleting
    Ready --> Failed
    Ready --> Deleting
    Failed --> Deleting
    Deleting --> CleanupFailed
    CleanupFailed --> Deleting
    Deleting --> Deleted: Verified absence and no unresolved operations
    Deleted --> Deleting: Late provider object discovered
```

These are allowed observed-state transitions defined by the domain. Desired state and lease rules impose additional constraints. Lease renewal does not itself require a state transition. Quota and credential cleanup depend on confirmed provider absence and resolved operations.

Local Docker provisioning is implemented. Operation progress is read through the API; SSE progress streaming and cloud resource provisioning are not implemented.

Sources: [Request handler](../../src/hub/application/resource_management/submit_database_request/handler.py) · [Resource repository](../../src/hub/infra/persistence/repositories/resource.py) · [Relay](../../src/shared/outbox/relay.py) · [Resource worker](../../src/hub/application/resource_management/workers/resource_operations/handler.py) · [Lifecycle](../../src/hub/domain/resource_management/resource_lifecycle.py)
