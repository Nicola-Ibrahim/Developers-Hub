# Dependency Injection and Scopes

[Architecture index](../README.md)

Dishka manages dependency lifetimes. A scope defines the lifetime of an instance; a transaction defines atomicity. Developers-Hub primarily uses APP, REQUEST and ACTION.

API and worker composition are separate roots. The API root registers Identity, Hub, OPA, HTTP, and cross-context access adapters. The Taskiq root registers runtime settings, the database, resource credential encryption, and worker services; it does not import the API Hub or Identity provider graphs. API tests compose the API graph; worker tests compose the worker graph.

Identity and Hub handler registries are discovered from typed `CommandHandler` and
`QueryHandler` declarations in each application package. Their providers register
those discovered handler classes in `Scope.ACTION`; adding a normal use case does
not require a second manual handler binding. Repository interfaces, external
clients, and resource lifecycle dependencies keep explicit bindings. Providers
whose entire graph has one lifetime set a provider-level default scope; mixed
providers declare the scope on each binding.

## Scope hierarchy

```mermaid
---
config:
  theme: dark
---
flowchart LR
    Runtime["RUNTIME"] --> App["APP"] --> Session["SESSION"] --> Request["REQUEST"] --> Action["ACTION"] --> Step["STEP"]
    classDef active fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    class App,Request,Action active
```

## Dependency lifetimes

```mermaid
---
config:
  theme: dark
---
flowchart TB
    subgraph APP["Scope.APP — Application Lifetime"]
        Engine["AsyncEngine"] --> Factory["Session Factory"]
        Security["Security Services"]
        OPA["OPA Client"]
        subgraph REQUEST["Scope.REQUEST — HTTP Request"]
            Credentials["RequestCredentials"]
            HM["PlatformModule"] --> Auth["RequestAuthenticator"] --> IM["IdentityModule"]
            Credentials -.-> IM
            Credentials -.-> HM
            subgraph A1["ACTION 1 — Authentication"]
                M1["Mediator"] --> H1["Authentication Handler"] --> R1["Identity Repository"] --> S1["AsyncSession A"]
                U1["UnitOfWork"] --> S1
            end
            subgraph A2["ACTION 2 — Platform Operation"]
                M2["Mediator"] --> H2["Application Handler"] --> R2["Hub Repository"] --> S2["AsyncSession B"]
                U2["UnitOfWork"] --> S2
            end
            IM --> M1
            IM --> U1
            HM --> M2
            HM --> U2
        end
        Factory -.->|Create| S1
        Factory -.->|Create| S2
    end
    classDef module fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    classDef transaction fill:#17342e,stroke:#4ade80,color:#f1f5f9
    class IM,HM module
    class U1,U2,S1,S2 transaction
```

The sibling ACTION scopes are opened sequentially for this representative request. Repositories within an action share its session. Ordinary handlers resolve in that action; domain models are not scoped DI services by default.

## REQUEST versus ACTION

```mermaid
---
config:
  theme: dark
---
flowchart TB
    subgraph ExampleA["REQUEST-scoped session — Alternative"]
        A1["Operation 1"] --> AS["Shared AsyncSession"]
        A2["Operation 2"] --> AS
    end
    subgraph ExampleB["ACTION-scoped sessions — Current design"]
        subgraph B1["Action 1"]
            O1["Operation 1"] --> S1["AsyncSession A"]
        end
        subgraph B2["Action 2"]
            O2["Operation 2"] --> S2["AsyncSession B"]
        end
        B1 -->|Complete before next action| B2
    end
```

A request-scoped session can execute multiple transactions; separate action scopes additionally isolate session lifetimes. Separate actions are not automatically atomic together.

## Scope lifecycle

```mermaid
---
config:
  theme: dark
---
sequenceDiagram
    participant API as FastAPI
    participant M as PlatformModule
    participant I as IdentityModule
    participant C as Dishka Container
    participant DB as PostgreSQL
    Note over API,DB: REQUEST scope opened
    API->>M: Command
    M->>I: Authenticate via RequestAuthenticator
    rect rgba(59,130,246,0.10)
        I->>C: Open ACTION 1 and resolve dependencies
        C-->>I: UnitOfWork with session A
        I->>DB: Authenticate within transaction via adapters
        I->>DB: Complete transaction
        I->>C: Close ACTION 1
    end
    I-->>M: Trusted identity via authenticator
    rect rgba(34,197,94,0.10)
        M->>C: Open ACTION 2 and resolve dependencies
        C-->>M: UnitOfWork with session B
        M->>DB: Begin transaction via UnitOfWork
        M->>M: Authorize and dispatch via Mediator
        M->>DB: Complete transaction via UnitOfWork
        M->>C: Close ACTION 2
    end
    M-->>API: Result
    Note over API,DB: REQUEST scope closed
```

| Scope | Dependencies |
| --- | --- |
| APP | Settings, engine, session factory, OPA client and security services |
| REQUEST | API credentials, modules and request authenticator; worker services that need request-level lifetime |
| ACTION | Ordinary handlers, repositories, AsyncSession and transaction manager |

Longer-lived dependencies must not capture shorter-lived instances. Modules open child containers and resolve action dependencies explicitly.

Sources: [Dishka documentation](https://dishka.readthedocs.io/en/stable/) · [Database providers](../../src/shared/db/providers.py) · [Hub providers](../../src/hub/infra/providers.py) · [Identity providers](../../src/identity/infra/providers.py)
