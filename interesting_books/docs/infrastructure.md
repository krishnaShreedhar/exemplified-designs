# Infrastructure & Scaling

## Overview

The system is deployed on Kubernetes (EKS or GKE). Infrastructure is provisioned as code using Terraform. All stateful services (Postgres, Redis, Kafka) run as managed cloud services to reduce operational burden. The application layer is fully containerized and horizontally scalable.

---

## Component Map

| Component | Technology | Deployment |
|---|---|---|
| API Server | FastAPI (Python) | K8s Deployment |
| Vision Service | Python + HuggingFace | K8s Deployment (GPU node pool) |
| Enrichment Service | Python | K8s Deployment |
| Ranking Service | Python | K8s Deployment |
| Agent Service | Python + Anthropic SDK | K8s Deployment |
| Message Broker | Apache Kafka | Managed (Confluent Cloud / MSK) |
| Primary DB | PostgreSQL 16 | Managed (RDS / Cloud SQL) |
| Cache / Session | Redis 7 | Managed (ElastiCache / Memorystore) |
| Object Storage | S3-compatible | AWS S3 / GCS |
| Container Registry | ECR / Artifact Registry | Managed |
| Ingress | NGINX Ingress Controller | K8s DaemonSet |
| TLS Termination | cert-manager + Let's Encrypt | K8s |

---

## Kubernetes Architecture

### Namespaces

| Namespace | Purpose |
|---|---|
| `app` | All application workloads |
| `data` | Kafka consumers, pipeline jobs |
| `monitoring` | Prometheus, Grafana, Loki |
| `infra` | cert-manager, nginx-ingress, external-dns |

### Deployments

| Service | Min Replicas | Max Replicas | Autoscale Trigger |
|---|---|---|---|
| API Server | 2 | 10 | CPU > 60%, RPS > 500 |
| Vision Service | 1 | 4 | GPU utilization > 70% |
| Enrichment Service | 1 | 6 | Kafka lag > 100 messages |
| Ranking Service | 2 | 8 | CPU > 60% |
| Agent Service | 1 | 4 | Active conversation count |

### Resource Requests & Limits

| Service | CPU Request | CPU Limit | Memory Request | Memory Limit | GPU |
|---|---|---|---|---|---|
| API Server | 250m | 1 | 256Mi | 512Mi | — |
| Vision Service | 500m | 2 | 1Gi | 4Gi | 1× T4 |
| Enrichment Service | 250m | 1 | 256Mi | 1Gi | — |
| Ranking Service | 250m | 1 | 256Mi | 512Mi | — |
| Agent Service | 250m | 1 | 256Mi | 512Mi | — |

---

## Infrastructure as Code (Terraform)

### Module Structure

```
terraform/
├── modules/
│   ├── networking/      # VPC, subnets, security groups
│   ├── kubernetes/      # EKS/GKE cluster + node pools
│   ├── database/        # RDS Postgres instance
│   ├── cache/           # ElastiCache Redis
│   ├── kafka/           # MSK / Confluent cluster
│   ├── storage/         # S3 buckets + IAM
│   └── dns/             # Route53 / Cloud DNS
├── envs/
│   ├── dev/
│   ├── staging/
│   └── prod/
└── main.tf
```

### Environment Matrix

| Config | Dev | Staging | Prod |
|---|---|---|---|
| K8s nodes | 2× t3.medium | 3× t3.large | 5× m5.xlarge + GPU pool |
| DB instance | db.t3.micro | db.t3.medium | db.r6g.large (Multi-AZ) |
| Redis | cache.t3.micro | cache.t3.small | cache.r6g.large (cluster) |
| Kafka | Single broker | 3 brokers | 6 brokers (replication 3) |
| Auto-scaling | Off | On | On |
| Backup | None | Daily | Daily + PITR 7 days |

---

## CI/CD Pipeline

```
PR Opened
    │
    ├── Lint & type-check (ruff, mypy)
    ├── Unit tests
    ├── Integration tests (against ephemeral test DB)
    ├── DB migration dry-run
    └── Docker image build

Merge to main
    │
    ├── Build & push Docker image (tagged with git SHA)
    ├── Deploy to staging (Helm upgrade)
    ├── Run smoke tests against staging
    └── Gate: manual approval for prod

Prod Deploy
    │
    ├── Blue/green rollout via Helm
    ├── Automated rollback on error rate spike
    └── Slack deploy notification
```

### Helm Chart Structure

```
helm/interesting-books/
├── Chart.yaml
├── values.yaml           # Defaults
├── values.staging.yaml
├── values.prod.yaml
└── templates/
    ├── deployment.yaml
    ├── service.yaml
    ├── hpa.yaml
    ├── ingress.yaml
    └── configmap.yaml
```

---

## Security

| Concern | Approach |
|---|---|
| Secrets | Kubernetes Secrets + AWS Secrets Manager / GCP Secret Manager |
| Network | All inter-service traffic within cluster via mTLS (Istio or Linkerd) |
| DB access | Service-account-scoped IAM roles; no shared superuser credentials |
| Image scanning | Trivy scan in CI; block deploy on critical CVEs |
| RBAC | Least-privilege K8s RBAC per namespace |
| TLS | All external traffic TLS 1.2+; cert-manager auto-renew |
| Rate limiting | NGINX Ingress rate-limit annotations per endpoint tier |

---

## Disaster Recovery

| Scenario | RTO | RPO | Strategy |
|---|---|---|---|
| Pod crash | < 1 min | 0 | K8s restart policy + health probes |
| Node failure | < 5 min | 0 | Multi-AZ node groups, pod anti-affinity |
| DB failure | < 15 min | < 5 min | RDS Multi-AZ automatic failover |
| Region failure | < 4 hours | < 1 hour | Cross-region S3 replication + DB snapshot restore |
| Bad deploy | < 2 min | 0 | Automated rollback on elevated error rate |
