# Interesting Books

## Why I'm Building This

Sunnyvale library sells books donated by other readers. These are mostly in great condition and are priced generously at about 1/3rd below retail. This circulates books amongst readers while creating a great donation opportunity. Whenever I visit the library, I'm happy to see so many books at sale and want to buy the best — but due to time constraints I may not be able to select the best book available based on my preferences to build my home library or reading list. I simply want to take a few pictures of all the books available and select 1 or 2 based on book reviews and other interesting conditions.

Alongside showcasing my AIML system design and large-scale SWE skillsets, I want to build an interesting app to solve my use case at scale. And if someone else wants to use it, I want to make it available with **anonymity, integrity, and privacy by design**.

---

## What It Does

You point your phone camera at a shelf of books. The app tells you which one to buy.

Behind that simple interaction is a full ML-powered pipeline: computer vision detects each book spine, OCR extracts title and author, an enrichment layer fetches ratings and generates summaries, and a ranking engine scores every book against your personal reading preferences — preferences built through a natural conversation with an AI agent.

---

## Architecture Overview

```
[Mobile/Web App]
      │  Upload shelf photo
      ▼
[API Server — FastAPI]
      │  Async job → Kafka
      ▼
[Vision Service]  ──→  OCR book spines (HuggingFace TrOCR + DETR)
      │
      ▼
[Enrichment Service]  ──→  Resolve ISBN, fetch ratings, generate summaries (Claude)
      │
      ▼
[Ranking Service]  ──→  Score books against user preference profile
      │
      ▼
[API Server]  ──→  Return ranked recommendations to client

[Agent Service]  ──→  Conversational preference builder (Claude)
```

All services run on Kubernetes, communicate over Kafka, and share a PostgreSQL + Redis data layer.

---

## Documentation

| Module | Description |
|---|---|
| [Database Design](docs/database.md) | Schema, tables, indexes, caching strategy |
| [API Design](docs/api-design.md) | REST endpoints, request/response contracts, auth, rate limits |
| [AI / ML Pipeline](docs/ai-ml-pipeline.md) | Vision, OCR, enrichment, ranking, agent design, Kafka topics |
| [Frontend](docs/frontend.md) | Next.js app, pages, component structure, mobile PWA |
| [Infrastructure & Scaling](docs/infrastructure.md) | Kubernetes, Terraform IaC, CI/CD, security, disaster recovery |
| [Observability](docs/observability.md) | Metrics, alerting, logging, tracing, dashboards, health probes |

---

## Feature Roadmap

| # | Feature | Status |
|---|---|---|
| 1 | **Book recommendation from shelf photo** — core ML pipeline | Planned |
| 2 | **Book catalog DB** — metadata, ratings from Goodreads/Amazon/OpenLibrary | Planned |
| 3 | **Personalized reading list** — CRUD with status lifecycle | Planned |
| 4 | **Preference profile API** — structured user preferences | Planned |
| 5 | **AI preference agent** — conversational onboarding and refinement | Planned |
| 6 | **Data enrichment pipeline** — Kafka-orchestrated, fault-tolerant | Planned |
| 7 | **Web/mobile app** — Next.js PWA, camera upload, chat UI | Planned |
| 8 | **Kubernetes deployment** — multi-service, autoscaling | Planned |
| 9 | **IaC** — Terraform modules for full cloud provisioning | Planned |
| 10 | **Observability stack** — Prometheus, Grafana, Loki, OTel tracing | Planned |

---

## Design Principles

| Principle | How it's applied |
|---|---|
| **Privacy by design** | Anonymous sessions work end-to-end; no PII required |
| **Anonymity** | Pseudonymous handles; no email required; data exportable and deletable |
| **Integrity** | Idempotent pipelines; soft deletes; audit columns on every table |
| **Scalability** | Kafka-decoupled services; horizontal autoscaling on K8s |
| **Observability** | Structured logs, distributed traces, and business metrics from day one |
| **Simplicity first** | Each service does one thing; no shared-mutable-state between services |

---

## Tech Stack Summary

| Layer | Technology |
|---|---|
| API | FastAPI (Python) |
| ML / Vision | HuggingFace Transformers (DETR, TrOCR) |
| AI Agent | Claude via Anthropic API |
| Message Queue | Apache Kafka |
| Primary DB | PostgreSQL 16 |
| Cache | Redis 7 |
| Object Storage | AWS S3 |
| Frontend | Next.js 14, Tailwind CSS, PWA |
| Container Orchestration | Kubernetes (EKS/GKE) |
| IaC | Terraform |
| Observability | Prometheus · Grafana · Loki · OpenTelemetry |
| CI/CD | GitHub Actions + Helm |
