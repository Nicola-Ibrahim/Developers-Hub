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

Sources: [Compose](../../compose.yaml) · [AWS Terraform](../../infrastructure/terraform/aws-platform/) · [Infrastructure guide](../../infrastructure/README.md)
