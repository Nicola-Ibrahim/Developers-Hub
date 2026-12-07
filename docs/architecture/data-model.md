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
    users ||--o{ browser_sessions : opens
    users ||--o{ api_tokens : owns
    projects ||--o{ api_tokens : scopes
    projects o|--o{ browser_sessions : selected_by
    users {
        uuid id PK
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
    browser_sessions {
        uuid id PK
        uuid user_id FK
    }
    api_tokens {
        uuid id PK
        uuid user_id FK
        uuid project_id FK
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
    resources ||--o{ resource_activity : records
    operations ||--o{ resource_activity : produces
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

Quota budgets and additional security, activity and recovery tables are omitted for clarity. This is not a complete schema dump.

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
