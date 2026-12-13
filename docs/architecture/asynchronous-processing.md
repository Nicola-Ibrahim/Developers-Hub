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
    API["FastAPI"] --> M["HubFacade"] --> D["Mediator"] --> H["RequestResourceHandler"]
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

The repository locks the project and quota rows and reads project configuration, environment existence, and current reservations into `ResourceAdmission`. The domain validates those facts and applies the capacity invariant while the locks remain held in the Module transaction. The handler rechecks idempotency after the quota lock, then coordinates persistence of the resource, operation, reservation, idempotency record, and outbox message. Resource operation claims, heartbeats, completion, cancellation, retry eligibility, and lifecycle transitions are represented by domain behavior and persisted in short worker transactions.

## GitHub webhook cleanup

The public `/api/v1/webhooks/github` endpoint checks the request-size limit and validates GitHub's SHA-256 signature using `BACKEND_GITHUB_WEBHOOK_SECRET`. A signed pull-request close event is dispatched as an internal Hub command. OPA authorizes that system action, and the Module commits an outbox message with the GitHub delivery UUID as its idempotency key. The worker relay publishes the message to Taskiq, where the environment worker finds matching preview instances and invokes the normal transactional cleanup handler. The API does not import Taskiq; the scheduled pull-request poller remains a recovery path for missed webhook deliveries.

Each image build attempt has a configurable execution deadline through `BACKEND_BUILD_EXECUTION_TIMEOUT_SECONDS` (default 1800 seconds, maximum 14400). The deadline covers source retrieval and remote BuildKit execution. A timeout cancels the active provider call, records a retryable `build_execution_timeout`, and uses the existing retry, claim, and generation fencing behavior.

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
    participant A as ResourceAdmission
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
        R->>DB: Lock project and quota rows; load environment and usage facts
        R-->>H: Locked ResourceAdmission facts
        H->>R: Recheck idempotency under the quota lock
        R-->>H: No prior request
        H->>A: Validate scope and capacity facts
        H->>R: add_resource and add_operation
        R->>DB: Persist resource and operation
        H->>R: reserve_capacity
        R->>DB: Persist reservation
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
        Reconcile["Provider Reconciliation Task"]
    end
    Redis -->|Relay task| Relay
    Redis -->|Recovery task| Recovery
    Redis -->|Reconciliation task| Reconcile
    Relay -->|Claim committed messages| Outbox
    Relay -->|Publish resource operation| Redis
    Redis -->|Operation ID| Executor
    Executor -->|Claim and validate| Operation
    Executor -->|Provision / Inspect / Delete| Docker["Docker Provider"]
    Executor -->|Persist outcome| DB
    Recovery -->|Find recoverable operations| Operation
    Recovery -->|Rearm messages| Outbox
    Reconcile -->|Discover owned provider resources| Docker
    Reconcile -->|Reconcile observed IDs| DB
    classDef service fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    class Relay,Executor,Recovery,Scheduler service
```

The relay is a task inside the worker runtime, not a separately deployed relay service. The scheduler triggers periodic relay, recovery, resource-expiration, and provider-reconciliation tasks. Provider discovery and candidate loading happen outside state-update transactions. Each provider reconciliation pass loads candidates for that target only, so one adapter cannot schedule inspection work for resources owned by another provider. `ResourceWorkerHandler` decides whether a late provider object needs cleanup or a ready resource needs inspection; the persistence adapter applies the accepted transition with revision and operation checks and records unknown provider objects.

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
    S->>W: Run expiry orchestration
    W->>Q: Find expired resource candidates
    Q->>DB: Short locked read transaction
    Q-->>W: Resource and deletion-operation snapshots
    W->>W: Apply lease-expiry domain transition
    W->>Q: Persist deletion intent with expected revisions
    Q->>DB: Lock, compare, save, and enqueue atomically
    B->>W: Resource operation ID via Taskiq task
    W->>Q: Claim operation
    Q->>DB: Short persistence transactions
    Q-->>W: Job or no eligible operation
    alt Job claimed
        par Provider effect
            W->>G: Acquire resource effect guard
            G->>DB: Acquire advisory lock
            alt Guard acquired and job valid
                W->>Q: Load claim-fenced domain snapshot
                Q->>DB: Short locked read transaction
                Q-->>W: Resource, operation, and database time
                W->>W: Decide whether execution is still valid
                W->>P: Provision, inspect or delete
                P-->>W: Provider outcome
                W->>W: Apply success or deletion domain behavior
                W->>Q: Persist transition using expected snapshots
                Q->>DB: Lock, compare, persist, and enqueue atomically
            else Guard unavailable or provider failure
                Note over W,Q: ProviderFailure is handled by worker
            end
            W->>G: Exit guard context
            G->>DB: Release advisory lock if acquired
            opt ProviderFailure raised
                W->>Q: Load claim-fenced failure snapshot
                Q->>DB: Short locked read transaction
                W->>W: Apply retry, failure, and cleanup policy
                W->>Q: Persist operation and resource changes
                Q->>DB: Lock, compare, persist, and enqueue atomically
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

If a claimed operation becomes invalid, the worker skips the provider effect. Claim, heartbeat, expiry and reconciliation decisions use PostgreSQL time sampled after the relevant row locks are acquired. The guard holds a PostgreSQL connection for its advisory lock, but does not keep a long-running state-update transaction open. Recovery tasks handle interrupted operations. Claims, generation checks and verified provider cleanup protect state transitions. A ready resource owns its validated endpoint in domain state; leaving the ready state clears the endpoint so connection reads cannot expose it during cleanup.

Expiration sweeping and provider reconciliation are separate scheduled Taskiq operations. They are not run before individual resource operations. Expiry handling, operation claiming, pre-execution cancellation, ready observations, provider failures, deletion confirmation, and provider-reconciliation decisions are orchestrated by `ResourceWorkerHandler`: it loads claim- or revision-fenced domain snapshots, applies `Resource` and `ResourceOperation` behavior, then asks the persistence adapter to compare and persist the proposed transition. Resource state, operation state, cleanup of credentials and reservations, and any required outbox wake-up are committed atomically. The worker decides due eligibility from the timestamp observed after acquiring candidate locks; claim persistence revalidates the operation revision, active claim, and execution deadline after acquiring its own locks. A worker whose claim expires or whose operation changes cannot start provider work. Provider discovery runs outside database state-update transactions.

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

Database resources can use a local Docker Engine, an operator-configured remote Docker Engine over verified HTTPS/mTLS, or an opt-in private AWS RDS target. RDS worker operations use the AWS default credential chain, ownership tags, encrypted storage, private subnet groups, configured security groups, verified TLS for role bootstrap, and explicit deletion confirmation. RDS target provisioning receives a two-hour domain deadline to cover database availability waits; ordinary targets retain the five-minute default. RDS is supported for standalone resource requests, not as a Docker preview dependency because the current deployment runtime cannot attach the RDS target's private VPC network. RDS adapter tests use fake AWS and PostgreSQL clients; no live AWS account was available for integration verification. Resource workers route durable jobs by the accepted target ID and fail closed when no matching provider is configured. When no resource provider is enabled, resource worker tasks stay inactive and do not require provider credentials; enabling a provider with incomplete configuration still fails fast. The catalog also supports an optional AWS EC2 virtual-machine target: its adapter validates the approved AMI owner, private subnet, security-group rules, instance profile, metadata settings, encrypted root volume, and ownership tags before returning a private endpoint. Cleanup searches all owned prior generations, discovers tagged EBS volumes independently of their instance, and keeps the durable deletion operation pending until EC2 confirms those volumes are absent. The EC2 target is disabled by default and requires operator-supplied region, image, network, capacity, and IAM configuration. A project-scoped query exposes the ready VM's private host and port only to its owner or a project admin. It does not create an SSH or Session Manager session; private routing and access credentials must be configured by the operator. Unit tests use a fake EC2 client; no AWS account or live EC2 environment was available for integration verification.

Build acceptance pins a GitHub commit and writes the build row and generation-keyed outbox message in the action transaction. A worker retrieves that revision and requests Engine build API version 2 (BuildKit) on the isolated remote Docker host; it never falls back to the legacy builder. It publishes an immutable OCI digest and records completion. Build list/get APIs expose progress; queued and running builds can be cancelled and terminal builds retried with a new generation. Retrying a failed preview build reopens its matching failed environment in the same Module transaction; mismatched, expired, or cleaning environments cannot be reopened. Cancelling a running build revokes its persisted claim; the worker heartbeat detects the revocation and closes the active BuildKit or registry-push HTTP response, while claim fencing rejects any late result. A linked active preview environment records a safe cancellation failure in the same API action transaction. Operators must enforce host-level network egress controls for base-image retrieval and remote `ADD`. Builder and registry interactions have fake-provider/unit coverage, but have not been verified against live infrastructure.

Docker SDK calls run on worker threads because the SDK is synchronous. If a worker coroutine is cancelled, the adapter signals active build streams where supported and waits for the SDK thread to finish cleanup before propagating cancellation. This keeps the per-operation effect guard held until an in-flight create or delete call has stopped, avoiding overlap with a retry or cleanup attempt.

Preview requests create an exact-commit build and an environment instance. They may include a PostgreSQL dependency and validated deployment plan. Workers record build and resource readiness in short transactions; when both prerequisites are ready, a stable outbox handoff creates and schedules the deployment. Before creating that deployment, the worker verifies that the build's project, repository, and source revision match the preview environment; a mismatch fails the environment without deploying the image. The dedicated remote Docker runtime deploys digest-pinned images on internal-only per-generation networks behind operator-managed HTTPS ingress, verifies health, then retires older generations. Environment deletion and expiry schedule child cleanup and only complete after provider absence is confirmed. A periodic GitHub poll requests cleanup when a recorded pull request closes. Runtime secret resolution revalidates the database resource's project/environment association and readiness in a short transaction, then injects the decrypted connection string directly into the workload. Secret values do not enter deployment state, outbox payloads, or API responses. The complete preview flow is covered by unit and mocked-adapter tests; live remote Docker, registry, ingress, and end-to-end preview execution remain unverified. Resource operations, builds, and managed deployments expose bounded SSE status snapshots; every poll goes through the authorized Get query, and event history is not persisted. GitHub workflow runs remain available through scoped status and log queries.

A preview request may also specify one PostgreSQL version and an optional deployment plan. The preview handler invokes the resource request handler in the same Module action, so environment state, resource and operation rows, quota reservation, idempotency record, and provisioning outbox message commit atomically. The environment stores the requested database version and resource association; the resource worker persists readiness back to the environment aggregate even if the build is still running. When the optional deployment plan exists, deployment admission waits for both build and resource readiness; a stable transactional-outbox message is enqueued by whichever worker confirms the final prerequisite. The preview worker creates the deployment and its execution outbox message atomically. Before execution, the worker re-reads the project-scoped environment and resource associations in a short transaction, confirms the deployment and database resource are associated and ready, then decrypts the database credentials and supplies `DATABASE_URL` directly to the workload container. Secret values do not enter deployment state, outbox payloads, or API responses.

Generic resource requests resolve an operator-configured `InfrastructureTarget` and require the selected catalog option’s capability before admission. Supported kinds are PostgreSQL databases on Docker or AWS RDS, and (when explicitly enabled and configured) AWS EC2 virtual machines. Docker, RDS, and EC2 provider configuration is optional and disabled by default. Durable worker jobs carry the accepted target ID; a worker without a matching provider fails closed and records the failure for normal cleanup/retry handling.

Sources: [Request handler](../../src/hub/application/resources/request_resource.py) · [Resource repository](../../src/hub/infra/persistence/repositories/resource.py) · [Relay](../../src/shared/outbox/relay.py) · [Resource worker](../../src/hub/application/resources/provisioning.py) · [Lifecycle](../../src/hub/domain/resources/resource.py)
