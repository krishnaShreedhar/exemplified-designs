# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This repo contains **Interesting Books** — an AI-powered book recommendation system where users photograph library shelves and receive personalized reading recommendations. The project is currently in the **design/specification phase**: all architecture is documented in `interesting_books/docs/` but implementation has not begun.

## Architecture

The system is built as a set of decoupled microservices orchestrated via Kafka:

```
[Mobile/Web App (Next.js PWA)]
          ↓
[FastAPI API Server]
          ↓
    [Kafka Topics]
    ↙     ↓     ↘
[Vision]  [Enrichment]  [Ranking]
Service    Service       Service
(OCR)    (ISBN/Ratings)  (Scoring)
              ↑
         [Agent Service]
         (Claude-powered)
```

### Core Pipelines

1. **Vision Service** — DETR object detection finds book spines; TrOCR extracts title/author text
2. **Enrichment Service** — Resolves OCR text → ISBN via OpenLibrary/Google Books; fetches ratings (Goodreads, Amazon); calls Claude API to generate summaries
3. **Ranking Service** — Scores books against user preferences (genre 30%, rating 25%, social proof 15%, author 15%, vibe 10%, anti-preference −5%); returns top-5 with explanations
4. **Agent Service** — Claude-powered conversational agent that elicits and writes reading preferences to the database

### Async Scan Flow

`POST /scans` returns 202 immediately → Kafka pipeline processes → poll `GET /scans/{id}` or stream via WebSocket `GET /scans/{id}/stream`

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | FastAPI (Python 3) |
| ML/Vision | HuggingFace Transformers (DETR, TrOCR); Tesseract fallback |
| AI Agent | Claude via Anthropic API |
| Queue | Apache Kafka |
| Database | PostgreSQL 16 |
| Cache | Redis 7 |
| Storage | AWS S3 (shelf photos) |
| Frontend | Next.js 14 + Tailwind CSS + Zustand + TanStack Query |
| Infra | Kubernetes (EKS/GKE) + Terraform + Helm |
| Observability | Prometheus + Grafana + Loki + OpenTelemetry/Tempo |
| CI/CD | GitHub Actions |

## Database Schema (Key Tables)

- `users` — UUID-based, anonymous-first (email optional, stored as hash)
- `user_preferences` — Structured reading preferences built via agent conversations
- `books` — Catalog with ISBN, genres, ratings, Claude-generated summaries
- `image_scans` — Upload records with status lifecycle (pending → processing → completed/failed)
- `scan_results` — Books detected per scan with recommendation scores
- `reading_list` — Per-user list with status (want_to_read / reading / completed / dropped)

All tables include audit columns (`created_at`, `updated_at`); soft deletes where relevant.

**Redis key patterns:** `book:{id}` (1h TTL), `user_prefs:{user_id}` (15m), `scan_status:{scan_id}` (10m), `top_books:{genre}` (6h)

## Design Principles

- **Privacy by design** — anonymous sessions work end-to-end; no PII required; UUID-only in logs
- **Idempotent pipelines** — Kafka consumers use idempotency keys; retries are safe
- **Single responsibility** — each service does one thing; no shared mutable state between services
- **Observability from day one** — structured JSON logs, distributed traces (trace_id on every log line), Prometheus metrics for both system and business events

## Documentation

All architecture documentation lives in `interesting_books/docs/`:

- `api-design.md` — Full REST API spec (auth, scans, books, preferences, agent conversations), JWT tokens, rate limiting, RFC 7807 error format
- `ai-ml-pipeline.md` — Vision/OCR/Enrichment/Ranking/Agent detailed design, Kafka topics, model versioning
- `database.md` — PostgreSQL schema, indexes, migration approach, Redis caching strategy
- `frontend.md` — Next.js App Router structure, PWA configuration, mobile considerations
- `infrastructure.md` — Kubernetes namespaces/deployments, Terraform module layout, CI/CD pipeline, mTLS/RBAC
- `observability.md` — Prometheus metrics catalog, Grafana dashboards, logging schema, tracing spans
