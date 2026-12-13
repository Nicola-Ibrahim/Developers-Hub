# Data Model

[Architecture index](../README.md)

These ER diagrams show selected physical relationships, using database table names. SQLAlchemy models and migrations are authoritative for columns, constraints and nullability.

## Identity and project membership

```mermaid
---
config:
  theme: dark
---
erDiagram
    users ||--o{ memberships : has
    projects ||--o{ memberships : contains
    teams o|--o{ projects : owns
    users ||--o{ sessions : opens
    users ||--o{ password_setups : receives
    users {
        uuid id PK
        string username UK
        string display_name
        boolean is_active
        int security_version
        datetime created_at
    }
    projects {
        uuid id PK
        string name
        uuid owning_team_id FK
        boolean configured
    }
    memberships {
        uuid user_id PK, FK
        uuid project_id PK, FK
        string role
    }
    sessions {
        uuid id PK
        uuid user_id FK
        int security_version
        datetime created_at
        datetime last_seen_at
        datetime idle_expires_at
        datetime absolute_expires_at
        datetime revoked_at
    }
    login_throttles {
        string username_digest PK
        int failed_attempts
        datetime window_started_at
        datetime locked_until
    }
    password_setups {
        uuid id PK
        uuid user_id FK
        datetime created_at
        datetime expires_at
        datetime consumed_at
        datetime invalidated_at
    }
```

## Projects and repository integrations

```mermaid
---
config:
  theme: dark
---
erDiagram
    projects ||--o{ project_environments : defines
    projects ||--o{ platform_connectors : owns
    projects ||--o{ connected_repositories : contains
    users ||--o{ platform_connectors : connects
    platform_connectors ||--o{ connected_repositories : provides
    users ||--o{ repository_accesses : receives
    connected_repositories ||--o{ repository_accesses : grants
    memberships ||--o{ repository_accesses : qualifies
    platform_connectors {
        uuid id PK
        uuid project_id FK
        string provider
        uuid connected_by FK
        boolean connected
    }
    connected_repositories {
        uuid id PK
        uuid project_id FK
        uuid connector_id FK
        string provider
        boolean connected
    }
    repository_accesses {
        uuid repository_id PK, FK
        uuid user_id PK, FK
        uuid project_id FK
        string role
    }
```

Repository access assignments carry the project identity and use composite foreign keys to both the connected repository and project membership. This prevents cross-project grants and removes assignments in the same database transaction when a project membership or repository is deleted. Migration `e4b85c2a9170` backfills project scope and removes stale assignments without a matching membership.

Disconnecting a provider revokes its stored credential, disconnects every linked repository, revokes their repository access assignments, and retains connector and repository identities. Disconnecting an individual repository has the same repository-level effect and retains its row and delivery history. Reconnecting a connector reactivates only that connector; each repository must be deliberately reconnected and its access assignments granted again. Migrations `6f14c9a2b803` and `8b104f3d9c62` persist the lifecycle state. Repository reconnect preserves the existing repository identity.

Connector authorization material is stored in `platform_connectors.credential_ciphertext`, encrypted with connector identity as authenticated context and tagged with its encryption key ID. The payload can hold a provider access token or a GitHub App installation ID. Migration `91f26a8c4d30` renames the former `access_token_ciphertext` column without rewriting its bytes; legacy encrypted token payloads remain readable.

## Resource management

The Resource aggregate owns its opaque provider identity and endpoint lifecycle facts. Provider adapters return the verified provider identity with readiness observations; application handlers apply it through domain behavior, and persistence maps the resulting aggregate state.

Resource specifications are typed by resource kind. `DatabaseSpecification` stores the approved PostgreSQL version and capacity; `VirtualMachineSpecification` additionally pins the approved AMI ID, AMI owner, and network-profile ID. The persistence mapper records a specification discriminator and kind-specific values in the existing JSON configuration column. Legacy rows without a discriminator reconstruct as database resources; a VM worker rejects a retry whose accepted image or network profile no longer matches the configured target.

```mermaid
---
config:
  theme: dark
---
erDiagram
    projects ||--o{ resources : owns
    project_environments o|--o{ resources : contains
    users ||--o{ resources : requests
    projects ||--o{ builds : owns
    connected_repositories ||--o{ builds : source
    resources ||--o{ operations : tracks
    resources ||--o| reservations : reserves
    resources ||--o| resource_secrets : protects
    resources ||--o{ idempotency_records : references
    operations ||--o{ idempotency_records : references
    resources {
        uuid id PK
        uuid project_id FK
        uuid environment_id FK
        uuid owner_id FK
        string status
        string desired_state
        int revision
        int generation
        string provider_id
        datetime created_at
        datetime expires_at
        json configuration
        json endpoint
    }
    operations {
        uuid id PK
        uuid resource_id FK
        string action
        string status
    }
    reservations {
        uuid resource_id PK, FK
    }
    builds {
        uuid id PK
        uuid project_id FK
        uuid repository_id FK
        string source_commit_sha
        string configuration_digest
        string dockerfile_path
        string build_context
        string status
        int generation
        int version
        int attempts
        string artifact_digest
    }
```

Quota budgets, resource secrets, idempotency records, and worker recovery state are omitted for clarity. Password hashes and CSRF digests are intentionally omitted from the diagram. Persistent audit and activity history, and personal API tokens, are not part of the current schema.

In the domain model, `Resource.created_at` is derived from `ResourceLease.created_at`. The accepted maximum lease lifetime is stored with resource configuration and reconstructed as the lease's immutable limit, so later catalog changes do not alter existing resources. Password setup issuance, successful consumption, expiry, and invalidation are distinct lifecycle states. Migration `8c41d7a2e650` moves legacy post-expiry `consumed_at` values to `invalidated_at`; downgrade removes invalidated credentials instead of mislabeling them as consumed.

`Resource` owns a validated endpoint as lifecycle state: only a ready resource may expose one, and requesting deletion clears it before cleanup begins. Confirmed provider absence and the absence of unresolved provider operations are required to transition to `DELETED`; the confirmation time is domain state persisted with the tombstone. Migration `d86f2a9c31b0` backfills legacy deleted rows and constrains timestamp consistency. The encrypted database credentials remain separate persistence state in `resource_secrets`.

## Build lifecycle domain model

The delivery domain now models a build as a generation-fenced lifecycle over a fixed project, repository, approved image-build target, source commit, build-configuration digest, and target architecture. Admission requires the selected `InfrastructureTarget` to be available and advertise `image_build`; the persisted target ID records the selection. An OCI artifact is accepted only when its build identity, source revision, configuration, architecture, and timestamps match that build. Only a successful build exposes a deployable artifact; retry increments the generation so late results from an earlier attempt are rejected. Project and repository scoped build list/get queries expose lifecycle progress without exposing source credentials or provider internals. The build logs endpoint returns only the current generation's sanitized 64 KiB output tail; logs are stored separately from build domain state and committed atomically with the attempt transition. Queued and running builds can be cancelled; cancelling a running build revokes its database claim, and the worker heartbeat closes the active remote Docker build or registry-push response. Fencing prevents a late provider result from changing the cancelled build. A linked active preview environment records a safe `build_cancelled` failure in the same action transaction. Manual retries create a new generation and persist its outbox message in the same action transaction.

Build lifecycle state and its owned immutable artifact are persisted in the `builds` table by migrations `c6a902d813fe`, `47b13d0e9a2c`, and `af21b7c9d630`. Each accepted build retains its repository-relative Dockerfile and build-context paths; the domain validates traversal, absolute paths, invalid separators, and that the Dockerfile is inside the selected context. These accepted inputs are immutable through lifecycle transitions. Optimistic aggregate versions and the build generation fence stale attempts; worker claim tokens and expirations fence duplicate workers and allow expired claims to be recovered. A composite foreign key ensures the repository belongs to the build's project. `GetSourceArchiveQuery` resolves connector access for the scoped repository and requests only the immutable commit SHA; its external operation is protected by OPA. The GitHub adapter bounds archive transfer and expansion and rejects ZIP traversal and non-regular entries. The Taskiq build worker uses a short source-credential read transaction, retrieves the pinned source outside the transaction, and delegates to a dedicated HTTPS/mTLS Docker endpoint. The adapter packages only the selected context and applies build-step network, CPU, and memory limits; registry credentials are supplied only during artifact publication. `BuildWorkerHandler` constructs the claim, applies domain start/reclaim, heartbeat, success, failure, and retry behavior, then asks the persistence adapter to compare and store the resulting aggregate. The adapter does not choose retry policy or construct artifact state; it atomically stores a required retry outbox message when the handler supplies a retry time. Unit and mocked-adapter tests cover these paths; the configured remote Docker host and registry have not been tested live. Operators must also enforce host egress controls for base-image retrieval and remote `ADD` sources.

Project environment definitions own a maximum temporary-instance lifetime (one day by default, capped at 30 days). Administrators can update it through `PUT /api/v1/projects/{project_id}/environments/{environment_id}/policy`; migration `d402e7a5f16c` backfills existing definitions with the one-day default. `EnvironmentInstance.request()` takes the definition itself and derives the maximum expiry from it, so callers cannot supply a contradictory project or lifetime-policy fact.

`DeploymentSpecification` validates repository-relative Dockerfile and build-context paths, the application port, health-check path, resource requests, supported database dependencies, opaque secret references, preview lifetime, and target identity. A preview request may persist it on the environment instance as an accepted deployment plan; build-only previews may omit it. Repository paths are checked against unsafe archive entries by the isolated build workspace.

A build-only preview becomes ready once its build and dependencies are ready, without claiming that an application endpoint is deployed. A later explicit deployment request associates a deployment with that environment and returns it to preparing until the deployment health check succeeds.

`Deployment` is the Hub-managed, generation-fenced lifecycle that pins a successful build's immutable artifact, an environment instance, and an approved target. Explicit deployment requests validate a successful build, project/repository/environment source identity, target capability, active deployment count, aggregate CPU and memory capacity, and lifetime before saving the deployment, environment association, and outbox work in one action transaction. A preview that includes an accepted deployment plan uses a durable handoff when build success and resource readiness are both confirmed; deployment creation, environment association, and generation-fenced execution scheduling occur atomically, and stable identifiers make handoff replay safe. A worker runs the digest-pinned image on a dedicated Docker HTTPS/mTLS target, attaches it to an internal-only network with operator-managed HTTPS ingress, and exposes the endpoint only after an affirmative health observation. Claim tokens and expirations fence stale provider results; retry creates a new generation, old generations remain until the replacement passes health checks, and deletion is complete only after provider absence is confirmed. `EnvironmentInstance` separately tracks one requested project environment instance, its source revision, pull-request identity, required resource/deployment identities, readiness observations, expiry, and confirmed cleanup. A preview request resolves an open pull request to its exact head commit and atomically creates the environment and build records; it may also persist a validated deployment plan. Build and resource workers record readiness in short transactions, and the plan's outbox handoff is recovered periodically if delivery is lost. Build-only previews remain supported. Project members can request cleanup; the same handler atomically schedules child database/deployment deletion and persisted worker confirmations close the environment only after each provider object is absent. A periodic database sweep starts this flow at environment expiry. A separate 60-second GitHub poll closes preview environments when their recorded pull requests are closed. Environment cleanup cancels a queued or running build in the same action transaction before it advances child cleanup; the worker heartbeat stops remote provider work after claim revocation. Builds that pass their deadline expire the environment on completion. Dependency provisioning and scoped secret resolution are implemented for the optional PostgreSQL preview dependency; live remote-provider verification remains incomplete. GitHub's externally managed deployment records are queried separately by provider-deployment use cases and do not map to this aggregate.

Deployment endpoint values are parsed as HTTPS URLs and reject credentials, invalid authorities and ports, malformed percent escapes, control characters, query strings, and fragments. Deployment and build terminal states also require provider references and start timestamps to agree; retries cannot be scheduled before the previous attempt has completed.

## Outbox reference

```mermaid
---
config:
  theme: dark
---
flowchart LR
    Outbox[("Outbox Message")] -.->|Payload includes operation ID| Operation[("Operation Record")]
    Outbox -->|Published by relay| Broker[("Redis / Taskiq")]
```

The operation ID is carried in the message payload, not represented by a physical outbox-to-operation foreign key. External workflow and provider-deployment data is retrieved from GitHub.

Sources: [Identity models](../../src/identity/infra/persistence/models/) · [Hub models](../../src/hub/infra/persistence/models/) · [Migrations](../../migrations/)
