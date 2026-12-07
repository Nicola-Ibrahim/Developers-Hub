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

Sources: [CI workflow](../../.github/workflows/ci.yml) · [Release workflow](../../.github/workflows/release.yml)
