# Observability

## Overview

Three pillars: **metrics** (Prometheus + Grafana), **logs** (structured JSON → Loki), **traces** (OpenTelemetry → Tempo or Jaeger). All services emit the same telemetry contract so dashboards and alerts are uniform across the stack.

---

## Metrics

### Collection

| Component | Scrape Target | Interval |
|---|---|---|
| API Server | `/metrics` (FastAPI + `prometheus-fastapi-instrumentator`) | 15s |
| Vision Service | `/metrics` | 15s |
| Enrichment Service | `/metrics` | 15s |
| Ranking Service | `/metrics` | 15s |
| Kafka | JMX exporter | 30s |
| Postgres | `postgres_exporter` | 30s |
| Redis | `redis_exporter` | 30s |
| K8s cluster | `kube-state-metrics` + `node-exporter` | 15s |

### Key Business Metrics

| Metric | Type | Description |
|---|---|---|
| `scan_submitted_total` | Counter | Total image scans submitted |
| `scan_completed_total` | Counter | Scans that returned results |
| `scan_failed_total` | Counter | Scans that errored by stage |
| `scan_duration_seconds` | Histogram | End-to-end scan latency |
| `books_resolved_total` | Counter | Books successfully resolved from OCR |
| `books_unresolved_total` | Counter | OCR results that could not be matched |
| `recommendation_score` | Histogram | Distribution of top-1 recommendation scores |
| `agent_conversation_turns` | Histogram | Message turns per preference session |
| `reading_list_additions_total` | Counter | Books added to lists |

### System Metrics (Standard)

| Metric | Description |
|---|---|
| `http_request_duration_seconds` | Request latency by endpoint + status code |
| `http_requests_total` | Request rate by endpoint + method + status |
| `kafka_consumer_lag` | Per-topic consumer group lag |
| `db_query_duration_seconds` | Query latency by statement type |
| `cache_hit_ratio` | Redis hit rate per key pattern |

---

## Alerting Rules

| Alert | Condition | Severity | Notify |
|---|---|---|---|
| High error rate | `rate(http_requests_total{status=~"5.."}[5m]) > 0.05` | Critical | PagerDuty |
| Scan pipeline stuck | Kafka lag on `scan.submitted` > 200 for > 5 min | Warning | Slack |
| DB connection pool exhausted | `db_pool_available < 2` | Critical | PagerDuty |
| Vision service down | No scrape for > 2 min | Critical | PagerDuty |
| Slow API responses | p99 latency > 3s for > 5 min | Warning | Slack |
| High unresolved book rate | `books_unresolved_total / books_resolved_total > 0.3` | Warning | Slack |
| Redis memory > 80% | `redis_memory_used_bytes / redis_memory_max_bytes > 0.8` | Warning | Slack |

---

## Logging

### Format

All services emit structured JSON logs to stdout. Collected by Promtail and shipped to Loki.

```json
{
  "timestamp": "2026-03-17T10:23:45.123Z",
  "level": "INFO",
  "service": "api-server",
  "trace_id": "abc123",
  "span_id": "def456",
  "user_id": "uuid-or-null",
  "scan_id": "uuid-or-null",
  "event": "scan.submitted",
  "duration_ms": 45,
  "message": "Scan submitted to Kafka"
}
```

### Log Levels by Use Case

| Level | When to use |
|---|---|
| `DEBUG` | Request params, intermediate ML stage outputs (dev/staging only) |
| `INFO` | Normal lifecycle events (scan started, book resolved, preference updated) |
| `WARN` | Recoverable issues (API rate limit hit, fallback to backup source) |
| `ERROR` | Unrecoverable stage failure; scan or request could not complete |

### Sensitive Data Policy

- `user_id` logged as UUID only — no handles, email hashes, or PII
- Preference data **never** logged
- Image S3 keys logged only at DEBUG level
- All production logging defaults to INFO

---

## Distributed Tracing

### Setup

- **SDK:** OpenTelemetry Python auto-instrumentation
- **Exporter:** OTLP → Grafana Tempo (or Jaeger)
- **Propagation:** W3C TraceContext headers across all services and Kafka messages

### Trace Coverage

| Operation | Instrumented |
|---|---|
| HTTP request lifecycle | Auto (FastAPI middleware) |
| DB queries | Auto (SQLAlchemy OTel plugin) |
| Redis calls | Auto (redis-py OTel plugin) |
| Kafka produce/consume | Manual span wrap |
| HuggingFace inference | Manual span with `model`, `input_size` attributes |
| Claude API calls | Manual span with `model`, `prompt_tokens`, `completion_tokens` |

---

## Dashboards (Grafana)

| Dashboard | Key Panels |
|---|---|
| **System Overview** | RPS, error rate, p50/p95/p99 latency, active scans |
| **Scan Pipeline** | Kafka lag per topic, stage throughput, end-to-end duration histogram |
| **AI/ML Performance** | OCR confidence distribution, resolution rate, recommendation score distribution |
| **Database** | Query latency, connection pool, slow query count, WAL size |
| **Infrastructure** | Node CPU/memory, pod restarts, HPA scale events |
| **Business** | Daily scans, books resolved, reading list additions, DAU |

---

## Profiling

| Tool | Purpose |
|---|---|
| `py-spy` | CPU flame graphs for Python services on demand |
| `memray` | Memory profiling for enrichment / vision services |
| cProfile + Grafana Pyroscope | Continuous profiling in staging for regression detection |

Profiling is always opt-in in production (triggered via admin API endpoint) to avoid overhead.

---

## Health Probes

| Probe | Path | Checks |
|---|---|---|
| Liveness | `GET /health` | Process is alive |
| Readiness | `GET /health/ready` | DB connection, Redis connection, Kafka producer ready |
| Startup | `GET /health/startup` | Model loaded (Vision service), cache warmed |

All health endpoints return:
```json
{ "status": "ok" | "degraded" | "down", "checks": { "db": "ok", "redis": "ok" } }
```
