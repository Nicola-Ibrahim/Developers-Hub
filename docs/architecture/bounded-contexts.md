# Bounded Contexts

[Architecture index](../README.md)

Identity and Hub are logical bounded contexts within the same API application, not independently deployed microservices. Both use the shared control-plane database.

## Context map

```mermaid
---
config:
  theme: dark
---
flowchart TB
    API["FastAPI Endpoints"]
    subgraph I["Identity Bounded Context"]
        IM["IdentityModule"]
        Auth["IdentityRequestAuthenticator"]
        Accounts["Accounts"]
        Authentication["Authentication"]
        Sessions["Sessions"]
        Tokens["API Tokens"]
        Profile["Profile"]
        Auth --> IM
        IM --> Accounts
        IM --> Authentication
        IM --> Sessions
        IM --> Tokens
        IM --> Profile
    end
    subgraph B["Hub Bounded Context"]
        HM["PlatformModule"]
        Projects["Projects"]
        Integrations["Integrations"]
        Delivery["Delivery"]
        Resources["Resource Management"]
        HM --> Projects
        HM --> Integrations
        HM --> Delivery
        HM --> Resources
    end
    API --> IM
    API --> HM
    HM -->|Authenticate through shared port| Auth
    classDef boundary fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    class IM,HM boundary
```

The Hub depends on the shared `RequestAuthenticator` contract; Identity supplies its implementation.

| Area | Responsibility |
| --- | --- |
| Accounts | User lifecycle and credentials |
| Authentication | Credential verification |
| Sessions | Browser session lifecycle |
| API tokens | Issuance, verification and revocation |
| Profile | User profile and security activity |
| Projects | Project metadata, environments and membership |
| Integrations | Provider connectors, repositories and repository access |
| Delivery | Provider-backed workflow and deployment operations |
| Resource management | Temporary resources, quotas, leases and operations |

## Layer responsibilities

```mermaid
---
config:
  theme: dark
---
flowchart TD
    API["Presentation<br/>FastAPI"] -->|Invoke module contract| Module["Infrastructure Module"]
    Module -->|Dispatch| App["Application Handlers"]
    App -->|Use business behavior| Domain["Domain Models and Policies"]
    App -->|Depend on| Ports["Repository / Provider Contracts"]
    Module -->|Resolve adapters| Adapters["Infrastructure Adapters"]
    Adapters -.->|Implement| Ports
    Adapters -->|Map and reconstruct| Domain
    classDef boundary fill:#172b42,stroke:#60a5fa,color:#f1f5f9
    class Module,Domain boundary
```

Arrows indicate invocation or dependencies as labeled. Domain models are independent of transport, persistence and dependency injection frameworks. Some persistence adapters still coordinate domain policies and multi-record writes; see [transactions](transactions.md).

Sources: [Identity](../../src/identity/) · [Hub](../../src/hub/) · [Shared authorization](../../src/shared/authorization/)
