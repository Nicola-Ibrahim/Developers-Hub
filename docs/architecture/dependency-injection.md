# Dependency Injection and Scopes

[Architecture index](../README.md)

Dishka manages dependency lifetimes. A scope defines the lifetime of an instance; a transaction defines atomicity. Developers-Hub primarily uses APP, REQUEST and ACTION.

API and worker composition are separate roots. The API root registers Identity, Hub, OPA and HTTP dependencies. Hub receives the public IdentityFacade contract for browser-session authentication. The Taskiq root registers runtime settings, the database, resource credential encryption, and worker services; it does not import the API Hub or Identity provider graphs. API tests compose the API graph; worker tests compose the worker graph.

`IdentityModule` and `HubModule` are Dishka providers assembled by the API
composition root. During composition, `HandlerDiscovery` scans each bounded
context's application package for `@command_handler` and `@query_handler`
metadata, validates the registry, and registers those handler classes in
`Scope.ACTION`. Adding a normal use case does not require a separate handler
binding. Repository interfaces, external clients, and resource lifecycle
dependencies keep explicit bindings. Providers whose entire graph has one
lifetime set a provider-level default scope; mixed providers declare the scope
on each binding.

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
            HM["HubFacade"] -->|"IdentityFacade contract"| IM["IdentityFacade"]
            Credentials -.-> HM
            subgraph A0["ACTION — Browser session validation"]
                IClaims["Verify signed session claims"] --> IAuth["Revalidate account, session, credential version and CSRF"]
                IAuth --> IOpa["OPA decision"] --> IMed["Mediator"] --> IH["Identity handler"] --> IS["Identity repository / AsyncSession"]
                IU["UnitOfWork"] --> IS
            end
            IM --> IClaims
            Context["AuthenticatedPrincipal from ACTION context"] -.-> IH
            subgraph A1["ACTION — Hub operation"]
                M1["OPA then Mediator"] --> H1["Hub Handler"] --> R1["Hub Repository"] --> S1["AsyncSession A"]
                U1["UnitOfWork"] --> S1
            end
            HM --> M1
            HM --> U1
        end
        Factory -.->|Create| IS
        Factory -.->|Create| S1
    end
    classDef module fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    classDef transaction fill:#17342e,stroke:#4ade80,color:#f1f5f9
    class IM,HM module
    class U1,U2,S1,S2 transaction
```

An Identity protected operation validates and authorizes the browser session inside the same ACTION transaction used by its handler. The facade installs the verified immutable principal in that action's Dishka context before resolving the handler. For Hub operations, `IdentityFacade.authenticate()` validates the session in a short Identity action before Hub opens its own action; Hub then authorizes the requested project independently. Repositories within each action share its session. Domain models are not scoped DI services by default.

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
    participant M as HubFacade
    participant I as IdentityFacade
    participant C as Dishka Container
    participant DB as PostgreSQL
    Note over API,DB: REQUEST scope opened
    API->>M: Command
            M->>I: Authenticate browser cookie via IdentityFacade contract
    rect rgba(59,130,246,0.10)
        I->>C: Open ACTION 1 and resolve dependencies
        C-->>I: UnitOfWork with session A
        I->>DB: Authenticate within transaction via adapters
        I->>DB: Complete transaction
        I->>C: Close ACTION 1
    end
    I-->>M: Authenticated user and session identifiers
    rect rgba(34,197,94,0.10)
        M->>C: Open ACTION 2 and resolve dependencies
        C-->>M: UnitOfWork with session B
        M->>DB: Begin transaction via UnitOfWork
            M->>DB: Read trusted membership and target facts
            M->>M: Ask OPA, then dispatch via Mediator
        M->>DB: Complete transaction via UnitOfWork
        M->>C: Close ACTION 2
    end
    M-->>API: Result
    Note over API,DB: REQUEST scope closed
```

| Scope | Dependencies |
| --- | --- |
| APP | Settings, engine, session factory, OPA client and security services |
| REQUEST | API credentials, IdentityFacade, HubFacade; Taskiq worker handler |
| ACTION | Ordinary handlers, repositories, AsyncSession and transaction manager |

Longer-lived dependencies must not capture shorter-lived instances. Facades open child ACTION scopes and resolve operation dependencies from the active container.

Sources: [API composition root](../../src/api/composition.py) · [Worker composition root](../../src/worker/composition.py) · [Database providers](../../src/shared/db/providers.py) · [HubModule](../../src/hub/module.py) · [IdentityModule](../../src/identity/module.py) · [HandlerDiscovery](../../src/shared/mediator/discovery.py)
