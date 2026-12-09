# Bounded Contexts

[Architecture index](../README.md)

Identity and Hub are logical bounded contexts in one API application and share the control-plane database.

## Context map

```mermaid
flowchart TB
    API["FastAPI endpoints"]
    subgraph Identity["Identity bounded context"]
        IF["IdentityFacade"]
        Accounts["Accounts and credentials"]
        Auth["Login and browser sessions"]
        Profile["Profile"]
        IF --> Accounts
        IF --> Auth
        IF --> Profile
    end
    subgraph Hub["Hub bounded context"]
        HF["HubFacade"]
        Projects["Projects"]
        Integrations["Provider and repository integrations"]
        Delivery["External delivery status"]
        Resources["Resource management"]
        HF --> Projects
        HF --> Integrations
        HF --> Delivery
        HF --> Resources
    end
    API --> IF
    API --> HF
    HF -->|"IdentityFacade contract: validate browser session"| IF
    HF -->|"trusted facts and stable action"| OPA["OPA policy decision point"]
```

Hub uses Identity's public `IdentityFacade` contract to authenticate browser requests. Identity returns only the authenticated user and session identifiers. Hub reads project membership, repository access, ownership, and resource state from trusted database records inside the ACTION scope, then asks OPA before dispatching a protected operation.

| Area | Responsibility |
| --- | --- |
| Accounts | User lifecycle and credentials |
| Authentication | Password verification and browser session creation |
| Sessions | Browser session lifecycle and CSRF validation |
| Profile | User profile |
| Projects | Project metadata, environments and membership |
| Integrations | Provider connectors, repositories and repository access |
| Delivery | Provider-backed workflow and deployment operations |
| Resource management | Temporary resources, quotas, leases and operations |

There is no personal API token subsystem. Browser authentication uses a signed session cookie backed by a server-side session row. GitHub connector credentials and resource connection secrets are integration data, not user bearer tokens.

## Layer responsibilities

```mermaid
flowchart TD
    API["Presentation: FastAPI"] --> Facade["Module / Facade: authentication, OPA, transaction boundary"]
    Facade --> Mediator["Mediator"] --> Handler["Application handler"]
    Handler --> Domain["Domain behavior and invariants"]
    Handler --> Ports["Repository and provider contracts"]
    Adapters["Infrastructure adapters"] -.->|"implement"| Ports
    Adapters --> DB[("PostgreSQL")]
    Facade --> OPA["OPA"]
```

Sources: [Identity](../../src/identity/) · [Hub](../../src/hub/) · [Shared authorization](../../src/shared/authorization/)
