# Continuous Integration and Release Pipeline

[Architecture index](../README.md)

GitHub Actions validates code and publishes immutable backend, OPA and Compose OCI artifacts. Artifact publishing and environment deployment are separate processes.

## Continuous integration

```mermaid
---
config:
  theme: dark
---
flowchart TD
    Change["Push / Pull Request"] --> CI["CI Workflow"]
    CI --> Quality["Lint, formatting and type checking"] --> Tests["Unit and integration tests"]
    Tests --> Policy["Authorization policy checks"] --> Container["Container acceptance"]
    Container --> Stack["Packaged Compose acceptance"] --> Result{"All checks pass?"}
    Result -->|Yes| OK["CI Successful"]
    Result -->|No| Fail["CI Failed"]
    classDef success fill:#17342e,stroke:#4ade80,color:#f1f5f9
    classDef failure fill:#33232a,stroke:#f87171,color:#f1f5f9
    class OK success
    class Fail failure
```

This summarizes validation concerns, not exact step ordering. Terraform and Ansible validation are outside the application CI workflow.

## Release pipeline

```mermaid
---
config:
  theme: dark
---
flowchart TD
    Tag["Semantic Version Tag"] --> Auth["Verify Release Authorization"]
    Auth --> CI["Reusable CI Workflow"] --> Build["Build API and OPA Images<br/>AMD64 and ARM64"]
    Build --> Scan["Scan Immutable Image Digests"]
    Scan --> Test["Packaged Acceptance"]
    Test --> Candidate["Publish Candidate Compose OCI"]
    Candidate --> Verify["Verify Published Candidate"]
    Verify --> Promote["Promote Verified Digests and OCI Artifact"]
    Promote --> GHCR[("GitHub Container Registry")]
    classDef success fill:#17342e,stroke:#4ade80,color:#f1f5f9
    class Promote,GHCR success
```

Releases require authorized semantic tags on reviewed main history, `RELEASE_PUBLISH_ENABLED=true` and configured release-environment protections. The candidate stack is tested before promotion. Failed checks prevent downstream promotion.

## Published artifacts

```mermaid
---
config:
  theme: dark
---
flowchart LR
    Release["Release Workflow"]
    subgraph Registry["GitHub Container Registry"]
        API["Backend Image"]
        OPA["OPA Image"]
        Compose["Compose OCI Artifact"]
        Compose -->|References pinned digest| API
        Compose -->|References pinned digest| OPA
    end
    Release --> API
    Release --> OPA
    Release --> Compose
    Host["Consumer Docker Host"] -->|Pull and start| Compose
    Doppler["Doppler"] -.->|Runtime configuration| Host
```

Runtime secrets are not baked into published artifacts. AWS image mirroring is currently disabled.

Project onboarding can generate a customer-owned configuration proposal from the versioned
`fastapi-vps-postgresql` blueprint and publish it as a GitHub pull request. The generated Compose
stack keeps PostgreSQL data in a persistent volume, separates development and production Caddy
configuration, and stores only placeholders in `.env.example`. The pull request is never merged by
Hub. GitHub installations need repository content write and pull request write permissions; an
installation that lacks those permissions receives the provider's denied response. Onboarding
records the proposal and head commit. Project members can read the live PR state, including merge
status and the count of distinct reviewers whose latest approval applies to the current head. A
project administrator can explicitly accept the merged configuration; Hub rechecks the approved
head and merge state before persisting it and never merges on the customer's behalf. The proposed
customer-owned GitHub Actions workflows build the accepted source commit with pinned actions,
push immutable GHCR images, and write terminal GitHub Deployment records carrying the operation,
workflow run, source, configuration, environment, endpoint, and image identities. Service build and
persistent deployment requests are routed through durable customer-workflow tasks. Hub polls and
validates the provider run, exact terminal deployment record, immutable artifact digest, and public
health check before recording success. A successful dispatch alone is never treated as success.
Verified persistent deployments update the service/environment active-release record in the same
transaction as the deployment transition; failed candidates leave the prior active release intact.
Production promotion creates a new deployment for the same immutable development artifact rather
than rebuilding it. The generated workflow checks out the accepted configuration commit and uses
the customer-owned GitHub environment protections for production approval. A workflow failure
attempts to restore the prior image, but database migrations and customer runtime configuration can
prevent safe automatic rollback; the workflow reports the failure and does not mark the deployment
healthy. The generated workflow rolls back the application image only; it does not reverse schema
changes or restore a database. Apply migrations with the candidate image before starting the new
application (for example, `docker compose -f compose.yaml -f compose.production.yaml run --rm
application alembic upgrade head` when that image includes Alembic), and keep schema changes
compatible with the active and candidate images through health verification. Take and verify a
backup before destructive changes. Restore a backup only as a separate, explicitly confirmed
recovery operation.

After the customer merges and an administrator accepts that exact approved head, onboarding can
configure the `development` and `production` GitHub environments. Hub writes the verified VPS
connection values as encrypted environment secrets and adds the selected production reviewers;
it records `delivery_configured` only after both environment updates succeed. If the external call
partially succeeds, the administrator can safely retry the idempotent configuration step. The
GitHub App installation must grant the repository `Environments` read/write permission. Private
repositories also need a GitHub plan that supports environments and environment secrets; required
reviewer protection for private repositories requires an eligible plan. GitHub documents these
limits in [deployment environment access](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)
and the [environment secrets API](https://docs.github.com/en/rest/actions/secrets).

Sources: [CI workflow](../../.github/workflows/ci.yml) · [Release workflow](../../.github/workflows/release.yml)
