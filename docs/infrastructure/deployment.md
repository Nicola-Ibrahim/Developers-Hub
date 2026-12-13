# Deployment Architecture

[Architecture index](../README.md)

Docker Compose defines the local runtime. AWS Terraform defines an optional single-host hosting target, not a confirmed live deployment.

## Local runtime

```mermaid
---
config:
  theme: dark
---
flowchart TB
    Developer["Developer"] -->|Start workspace| Compose
    Doppler["Doppler"] -.->|Inject process environment| Compose
    Frontend["External Frontend"]
    subgraph Host["Docker Host"]
        subgraph Compose["Compose Network"]
            API["FastAPI"]
            OPA["OPA"]
            Worker["Taskiq Worker"]
            Scheduler["Taskiq Scheduler"]
            Migration["Alembic Migration"]
            Redis[("Redis")]
            DB[("PostgreSQL")]
            API --> OPA
            API --> DB
            Migration -->|Schema upgrades| DB
            Scheduler --> Redis
            Redis --> Worker
            Worker --> Redis
            Worker --> DB
        end
        Docker["Docker Engine"] --> Resource["Provisioned PostgreSQL Resource"]
        Worker -->|Configured Docker access| Docker
    end
    Frontend -->|HTTP| API
    API -->|REST| GitHub["GitHub API"]
```

Alembic completes before the API and worker start. Database and broker state persist in Docker volumes. Docker-backed provider execution requires suitable host-specific access; the published stack does not include socket mounts.

Optional GitHub App connector authentication uses `BACKEND_GITHUB_APP_ID` and `BACKEND_GITHUB_APP_PRIVATE_KEY` together. Compose forwards these names to the API and task worker; supply values through Doppler or the deployment environment. The API validates installation IDs against the configured App before storing them. Worker and API adapters mint installation access tokens with an App JWT, cache them in memory only until shortly before expiry, and call installation-scoped repository discovery. Existing encrypted provider access-token credentials remain supported. An App must be installed with the repository, pull-request, content-read, and Actions permissions required by the Hub operations you intend to use. No provider token or App key is required when the App connector mode is not used.

The configured Docker database target can use either a Unix socket or verified HTTPS with mutual TLS. Set `BACKEND_DOCKER_TARGET_ID` and `BACKEND_DOCKER_TARGET_NAME` to register the selected operator-managed target; the default ID `local` preserves existing resource references. For a remote Docker Engine, set `BACKEND_DOCKER_URL` to its HTTPS origin, set `BACKEND_DOCKER_TLS_ENABLED=true`, and provide `BACKEND_DOCKER_TLS_CA_PEM`, `BACKEND_DOCKER_TLS_CERTIFICATE_PEM`, and `BACKEND_DOCKER_TLS_PRIVATE_KEY_PEM` through Doppler or the deployment runtime. Compose forwards only the PEM values to `task-worker`; they are not in the committed Compose configuration or API container. Configure `BACKEND_DOCKER_BIND_HOST` and `BACKEND_ADVERTISED_HOST` as private IP addresses reachable by authorized workloads. Public and loopback remote bindings are rejected. The worker stores the PEM material in a private temporary directory for the Docker SDK and removes it when the worker shuts down. A live remote Docker Engine and its network path are still required to verify this configuration end to end. The deployment currently selects one database target per runtime; changing its ID requires draining existing operations and migrating or retaining the old target configuration until all resource operations finish.

Set `BACKEND_POSTGRES_VERSION` to the PostgreSQL major or major.minor version represented by the approved `BACKEND_POSTGRES_IMAGE`. The same configured version is advertised in the resource catalog and checked by the worker before it invokes Docker, so a queued request cannot silently run a different PostgreSQL version after worker configuration changes.

Optional `BACKEND_BUILD_*` settings describe a distinct image-build target and capacity. The Compose contract forwards the target's public identity and endpoint to the API and worker; builder mutual-TLS material and registry username/password go only to `task-worker`. The provider-credential decryption key is sent to the API as before and is also sent to the worker so it can retrieve connector-scoped source. When `BACKEND_BUILD_PROVIDER_ENABLED=true`, `BACKEND_BUILD_TARGET_ISOLATED=true` is also required: this is an operator assertion that the remote builder is dedicated to untrusted source builds and has no control-plane or workload secrets. The API accepts immutable-commit build requests and persists their work in the transactional outbox; the worker claims each generation, retrieves that exact GitHub revision, explicitly requests BuildKit through Engine build API version 2 on the dedicated remote Docker host, publishes an immutable OCI digest, and persists completion. The adapter fails closed if the target does not support BuildKit and removes its temporary local image tag after each attempt. Build list/get APIs and a bounded SSE status endpoint expose queued, running, failed, and successful states; managed deployments have the equivalent status stream. Each stream polls through a project/repository-scoped Get query and rechecks authorization, but it does not persist event history. Enabling builds also requires a reachable builder, complete mutual-TLS material, a registry, credentials, and explicit capacity. Queued and running builds reserve one configured concurrency slot; per-build CPU and memory limits divide the target total evenly across those slots. Docker build does not enforce configured storage capacity, so the remote host must enforce a disk quota and clean BuildKit cache and abandoned build data. The isolated builder host also needs network egress controls for base-image retrieval and remote `ADD`; disabling network access for Docker build steps alone does not enforce host-level isolation. There is no live builder or registry integration test in this environment. Separate optional `BACKEND_DEPLOYMENT_*` settings configure a dedicated Docker HTTPS/mTLS deployment target, immutable registry pulls, an explicit `runsc` or `kata` sandbox runtime, and an operator-managed ingress container/domain. Workload containers publish no host ports and join an internal-only per-generation network. The preview API creates the environment and build from an open PR's exact head commit and may persist an accepted deployment plan. When configured, build success and database readiness trigger a durable handoff that creates and schedules the workload; build-only previews remain supported. Deployment requests can supply non-secret public runtime variables; the deployment specification persists them and the worker passes them only to the workload container. A preview may also request one catalog-approved PostgreSQL version. The database worker persists encrypted credentials and readiness; immediately before deployment, the worker revalidates the project/environment association and readiness in a short database transaction, decrypts the secret, and passes `DATABASE_URL` directly to the workload container. Secret values are not returned by the API or stored in deployment state/task payloads. Health verification and old-generation retirement run in the worker. Project members can request environment deletion, and a 60-second task sweep requests the same child cleanup after expiration; resource and deployment workers report absence before the aggregate becomes deleted. A separate 60-second GitHub poll requests cleanup when the recorded pull request closes. Environment cleanup cancels queued or running builds before scheduling child cleanup; the worker heartbeat closes active remote build or registry requests after claim revocation. There is no live builder, registry, database Docker, or deployment-target integration test in this environment. Do not enable these providers until their remote hosts and network isolation have been validated by the operator.

### Shared database and deployment Docker target

A preview that includes both PostgreSQL and a managed deployment requires the database and deployment target IDs to match. Configure `BACKEND_DOCKER_TARGET_ID` and `BACKEND_DEPLOYMENT_TARGET_ID` to the same value only when both worker adapters use the same Docker HTTPS origin and identical mutual-TLS CA, client certificate, and key. Settings reject shared IDs when the Docker Engine endpoint or TLS identity differs. The catalog combines the two capabilities under that target identity while build targets remain separate. If the IDs differ, a preview with both a database and deployment is rejected before it requests the database resource.

Each provisioned PostgreSQL resource has its own internal Docker network. A deployment creates a separate internal per-generation network and attaches only its verified database dependency using a resource-specific DNS alias. The runtime validates Docker ownership labels, target identity, network isolation, and alias membership before starting the application, then detaches the dependency during cleanup. This provides a path for database-backed previews without giving the application network access to unrelated resources or general egress. This topology has adapter-fake coverage only; validate it against the actual remote Docker Engine and ingress before enabling it in production.

On the next scheduled reconciliation or provision attempt, a legacy owned PostgreSQL container using `network_mode=none` is checked against its full expected image, limits, labels, port binding, and volume mounts. Database reconciliation runs the provider's idempotent ensure operation, so the provider can record a migration marker before recreating that container on the private resource network; the existing data and configuration volumes are preserved and the database is not reseeded. The marker lets a retry recover if the worker stops after removing the old container. Unexpected container configuration or marker ownership fails closed. This migration path has fake-provider tests but has not been exercised against a live Docker Engine; back up the database volumes before upgrading.

## AWS hosting target

```mermaid
---
config:
  theme: dark
---
flowchart TB
    Internet["Internet"]
    subgraph AWS["AWS Region"]
        subgraph VPC["VPC — 10.42.0.0/16"]
            IGW["Internet Gateway"]
            subgraph Public["Public Subnet — 10.42.1.0/24"]
                SG["Security Group<br/>HTTP / HTTPS"]
                EC2["EC2 Host<br/>Optional platform runtime"]
                EBS[("Encrypted EBS")]
                SG --> EC2
                EC2 --> EBS
            end
            IGW --> SG
        end
        ECR["Amazon ECR"]
        S3[("S3 Backups")]
        SSM["AWS Systems Manager"]
    end
    Internet --> IGW
    EC2 -->|Image pulls when configured| ECR
    EC2 -->|Backup uploads when configured| S3
    EC2 <-->|Management| SSM
```

Terraform defines one public subnet and EC2 host, internet routing, security groups, IAM, ECR, encrypted EBS and S3 backup infrastructure. Security groups allow HTTP/HTTPS and optional restricted SSH, not database ingress. ECR availability does not imply image mirroring by the current release workflow.

The AWS target does not currently provision ALB, NAT Gateway, managed RDS or a multi-AZ deployment. Provisioning and deploying the application remain separate operational steps.

### Managed database and container-provider evaluation

An opt-in AWS RDS PostgreSQL adapter is available for standalone resource requests. It uses the worker's AWS default credential chain, creates only encrypted instances with public access disabled in an operator-provided DB subnet group and security groups, assigns deterministic provider identifiers and ownership tags, bootstraps the application role over TLS with certificate verification, and waits for confirmed absence during deletion. Instance class and storage are fixed by the approved catalog, capacity is reserved before dispatch, and resource operation deadlines can be extended per target up to two hours. RDS target values are forwarded to the API and worker; `BACKEND_RDS_CA_CERTIFICATE_PEM` is required only by the worker and should contain the AWS RDS CA bundle. The AWS role needs the exact RDS create/describe/tag/delete actions and must be restricted to the configured target and `devhub:*` ownership tags. AWS requires `rds:AddTagsToResource` authorization when tags are included during resource creation ([AWS RDS tag-on-create permissions](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/security_iam_id-based-policy-examples-grant-permissions-tags-on-create.html)). Database connections use `sslmode=verify-full` and the supplied CA bundle ([AWS PostgreSQL TLS guidance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)).

To configure the target, set `BACKEND_RDS_PROVIDER_ENABLED=true`, region, target identity, PostgreSQL version, instance class, storage size in GiB, DB subnet-group name, JSON-encoded security-group IDs, per-instance CPU/memory, and target resource/CPU/memory/storage capacities with the corresponding `BACKEND_RDS_*` names in Compose. `BACKEND_RDS_CA_CERTIFICATE_PEM` goes only to `task-worker`. Supply AWS access through an attached worker role when available, or through the existing worker-only AWS credential variables. Configure the DB subnet group with private subnets and security-group ingress limited to the worker and the approved clients that need database access. The worker must run in that VPC or have an operator-approved private route. Disabling or changing the target does not migrate or delete existing databases; retain the old target settings until its durable resource operations complete.

This target is deliberately not accepted as a database dependency for Docker previews: those workloads require the database and deployment adapters to share a verified private network and resource-specific DNS alias. Configure the worker inside the same VPC or with an approved private route to provision and bootstrap RDS instances. The target is disabled by default, fake-client covered, and has not been verified against a live AWS account. Terraform does not create its DB subnet group, security groups, or RDS instances.

The current deployment provider contract is implemented by the remote Docker runtime, which supplies the configured sandbox runtime, isolated per-generation networks, health checks, and operator-managed ingress. There is no ECS adapter. ECS needs a separate deployment contract for task/service ownership, private networking, image-pull authorization, generation fencing, routing, health checks, and deletion confirmation; the Docker runtime contract does not model those AWS service operations. ECS remains disabled until that complete adapter and mocked lifecycle coverage are implemented.

Sources: [Compose](../../compose.yaml) · [AWS Terraform](../../infrastructure/terraform/aws-platform/) · [Infrastructure guide](../../infrastructure/README.md)

## Optional EC2 resource target

An optional EC2 virtual-machine resource target is available behind `BACKEND_EC2_VM_PROVIDER_ENABLED=false` by default. To enable it, configure the `BACKEND_EC2_VM_*` values forwarded by Compose: region, target identity, AMI ID and 12-digit AMI owner ID, image version, instance type, network-profile ID, subnet, JSON-encoded security-group ID tuple, instance-profile ARN, root-device name and volume size, per-instance CPU/memory, and target resource/CPU/memory/storage capacities. Capacity validation reserves the configured root disk for every allowed instance. Each accepted resource persists the exact AMI ID, AMI owner ID, image version, and network-profile ID in its typed virtual-machine specification. A later worker retry rejects a changed image or network profile instead of silently provisioning different infrastructure. The worker uses Boto3's standard AWS credential provider chain (prefer an attached workload role); optional `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_SESSION_TOKEN` are forwarded only to the worker. They are never required in the API container.

Before each launch, the adapter verifies that the subnet is available and does not auto-assign public IPv4 addresses, that configured security groups belong to that subnet's VPC, that the pinned AMI is available and owned by the configured account, and that workload security-group rules contain no CIDR or prefix-list sources/destinations. Configure `BACKEND_EC2_VM_ALLOWED_PEER_SECURITY_GROUP_IDS` as a JSON-encoded tuple of operator-approved private service or administration security-group IDs. Workload security groups may reference only these peer groups; references to groups attached to workloads are rejected to prevent VM-to-VM access. Both attached and peer groups must belong to the configured private subnet's VPC. The adapter launches one tagged instance with no public IP, IMDSv2 required, metadata tags disabled, an explicit instance profile, and an encrypted `gp3` root disk that is deleted with the instance. It uses a deterministic EC2 client token and ownership tags to recover retries and only terminates instances whose full ownership tags match. No SSH key or public ingress is configured by the provider.

The worker role needs EC2 describe/run/terminate/delete-volume/tag actions and `iam:PassRole` restricted to the configured instance profile. The instance profile should be limited to required management functions (for example Systems Manager if operators use SSM). This target provisions and tears down EC2 instances through the existing durable resource-operation worker. Cleanup finds all matching older resource generations and confirms that owned tagged EBS root volumes are gone; it deletes a detached owned volume left after instance termination and retries while detachment or deletion is still in progress. A project-scoped endpoint query exposes the private host and port only to the resource owner or a project admin after the VM is ready; it does not broker a session or manage SSH credentials. Operators must provide a private network route and approved credentials separately. No live AWS account test has been run; keep the target disabled until the operator supplies the AMI, private network, least-privilege roles, and verifies the account configuration.

For standard private ECR registry hosts (`<account>.dkr.ecr.<region>.amazonaws.com`), the task worker uses its AWS default credential chain to request a fresh registry token for each image push and deployment pull. Do not configure static ECR tokens in the `BACKEND_BUILD_REGISTRY_*` or `BACKEND_DEPLOYMENT_REGISTRY_*` username/password settings; worker validation rejects that configuration. The worker already receives the optional `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_SESSION_TOKEN` names through Compose, or it can use an attached workload role. Grant the worker `ecr:GetAuthorizationToken` plus repository-scoped push permissions for builds (`ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, and `ecr:PutImage`) and pull permissions for deployment (`ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, and `ecr:BatchCheckLayerAvailability`). GHCR and other OCI registries continue to use worker-only static username/password credentials. ECR authentication has unit and fake-provider coverage but has not been exercised against an AWS account or remote Docker host.

Build progress is available at `/api/v1/projects/{project_id}/repositories/{repository_id}/builds/{build_id}/events`; managed deployment progress is available at `/api/v1/projects/{project_id}/repositories/{repository_id}/managed-deployments/{deployment_id}/events`. Both emit bounded server-sent status snapshots from the scoped Get query, rechecking authorization on each poll. `Last-Event-ID` suppresses a duplicate current snapshot, but the platform does not retain event history and reconnects may skip intermediate states. GitHub Actions workflow runs continue to use their scoped status and log queries.

`tests/acceptance/test_preview_lifecycle.py` exercises PR acceptance, immutable-source build completion, PostgreSQL readiness, deployment handoff, health verification, and environment cleanup through the real application handlers and domain models. It uses deterministic provider fakes, so it verifies orchestration and lifecycle invariants but does not replace live GitHub, Docker, registry, or AWS acceptance.
