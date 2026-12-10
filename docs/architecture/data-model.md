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
    platform_connectors {
        uuid id PK
        uuid project_id FK
        string provider
        uuid connected_by FK
    }
    connected_repositories {
        uuid id PK
        uuid project_id FK
        uuid connector_id FK
        string provider
    }
    repository_accesses {
        uuid repository_id PK, FK
        uuid user_id PK, FK
        string role
    }
```

## Resource management

```mermaid
---
config:
  theme: dark
---
erDiagram
    projects ||--o{ resources : owns
    project_environments o|--o{ resources : contains
    users ||--o{ resources : requests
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
        datetime created_at
        datetime expires_at
        json configuration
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
```

Quota budgets, resource secrets, idempotency records, and worker recovery state are omitted for clarity. Password hashes and CSRF digests are intentionally omitted from the diagram. Persistent audit and activity history, and personal API tokens, are not part of the current schema.

In the domain model, `Resource.created_at` is derived from `ResourceLease.created_at`. The accepted maximum lease lifetime is stored with resource configuration and reconstructed as the lease's immutable limit, so later catalog changes do not alter existing resources. Password setup issuance, successful consumption, expiry, and invalidation are distinct lifecycle states. Migration `8c41d7a2e650` moves legacy post-expiry `consumed_at` values to `invalidated_at`; downgrade removes invalidated credentials instead of mislabeling them as consumed.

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

The operation ID is carried in the message payload, not represented by a physical outbox-to-operation foreign key. External workflow and deployment data is retrieved from GitHub.

Sources: [Identity models](../../src/identity/infra/persistence/models/) · [Hub models](../../src/hub/infra/persistence/models/) · [Migrations](../../migrations/)
