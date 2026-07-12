# 001 — PoC Initial Implementation

**Date:** 2026-04-12  
**Branch:** main  
**Status:** Completed

---

## What Was Built

A working end-to-end single-user PoC consisting of two Docker services orchestrated via Docker Compose:

### API Service (`services/api/`)
- `POST /scans` — accepts a shelf image (JPEG/PNG), assigns a UUID scan_id, saves the file to a bind-mounted volume, writes a pending row to `scans.csv`, enqueues a background OCR job, and returns 202 immediately.
- `GET /scans` — returns all scan rows from `scans.csv`, newest-first.
- `GET /scans/{scan_id}` — returns scan metadata; when `status=completed` also includes the list of detected books from `results/{scan_id}.csv`.
- `GET /health` — liveness probe used by Docker healthcheck.
- TrOCR OCR pipeline (`microsoft/trocr-base-printed`) — shelf image is sliced into N configurable vertical strips, each rotated 90° CCW to normalise spine-text orientation, then passed through TrOCR. Results are written to per-scan CSV files.
- Startup recovery — any scans stuck in `processing` at shutdown are reset to `pending`.

### WebApp Service (`services/webapp/`)
- Single-page app served by nginx.
- Drag-and-drop (and click-to-browse) image upload.
- File preview before submission.
- Optimistic UI — scan appears immediately; status badge polls every 3 s until `completed`/`failed`.
- Expandable scan history rows showing detected books.
- Client-side title/author filter on each scan's result list.
- nginx reverse-proxies `/api/*` to the API container with timeout set to 300 s to accommodate slow CPU OCR.

### Infrastructure
- Docker bridge network `interesting_books_net` for container isolation.
- Single bind-mount `./data:/data` shared between host and API container.
- All tunable knobs (model name, device, strip count, ports, paths) exposed via `.env`.

---

## Key Architecture Decisions

| Decision | Rationale |
|---|---|
| CSV over Postgres | Zero dependency overhead for PoC; interface designed for drop-in replacement |
| `filelock` on `scans.csv` | FastAPI background worker and request handler run concurrently; serialised writes prevent torn rows |
| Eager TrOCR model load at startup | First request would time out (5–15 s load time) if lazy; lifespan hook gives clear fail-fast feedback |
| Vertical-strip slicing + 90° rotation | Books on shelves have vertical spine text; rotation normalises it for TrOCR which was trained on horizontal text |
| `$$` escaping in nginx template | Avoids envsubst blanking nginx's own `$host`/`$uri` variables while still substituting `${API_HOST}`/`${API_PORT}` |
| nginx `/api/` proxy with trailing slash | Strips the `/api` prefix before forwarding so FastAPI routes remain unprefixed and unchanged |
| `NGINX_ENVSUBST_FILTER` not used | Instead all nginx variables are escaped with `$$`; simpler and no nginx version dependency |
| SOLID layering | `StorageService` / `CsvRepository` / `OcrService` are injected via `Depends()`; swap any one without touching routers |

---

## Known Limitations (PoC scope)

- **Fixed-width spine slicing** — strips are equal-width; books of very different thicknesses will be mis-cropped. Acceptable for PoC; DETR bounding-box detection is the production fix.
- **TrOCR is line-level** — the model was trained on single text lines. Multi-line spines may produce garbled output. Horizontal-projection segmentation (finding actual text lines within a strip) would improve quality.
- **No authentication** — single-user, trusted network. JWT auth layer is specified in `docs/api-design.md`.
- **No GPU support by default** — CPU-only PyTorch wheel is used; set `TROCR_DEVICE=cuda` and rebuild with the CUDA wheel for a GPU host.
- **CSV is not ACID** — concurrent writes are serialised per-process via filelock but not across multiple API replicas. Replace with Postgres before scaling horizontally.
- **No streaming status** — results are polled every 3 s. WebSocket streaming endpoint (`GET /scans/{id}/stream`) is defined in the production API spec.
- **No image deduplication** — the same photo uploaded twice creates two independent scans.
- **Model downloaded at first boot** — ~334 MB to `./data/.hf_cache`. Subsequent boots reuse the cache. Plan for network access on first deployment.

---

## Recommended Next Steps

### High Priority (next iteration)

1. **Add DETR spine detection** — replace fixed-width slicing with `facebook/detr-resnet-50` bounding-box detection so each TrOCR call receives an accurately cropped spine. Expected significant quality improvement.

2. **OpenLibrary/Google Books enrichment** — after OCR, resolve extracted titles to ISBNs and fetch structured metadata (canonical title, author, cover image, genre). This turns raw OCR text into actionable book data.

3. **Postgres + SQLAlchemy** — swap `CsvRepository` for a `PostgresRepository` using the same interface. The schema is already designed in `docs/database.md`. Enables concurrent API replicas, proper indexing, and full-text search.

4. **JWT authentication** — add the auth layer defined in `docs/api-design.md` (anonymous session tokens) so the service can be safely exposed beyond localhost.

### Medium Priority

5. **Kafka pipeline migration** — replace `BackgroundTasks` with a Kafka producer in `ScanService.create_scan()` and a standalone consumer service running `ocr_worker.process_scan()`. The function signature is already the right shape for this transition.

6. **Claude API integration** — add the Enrichment Service (Claude generates book summaries) and Agent Service (Claude converses with the user to build `user_preferences`). Both are specified in `docs/ai-ml-pipeline.md`.

7. **Ranking Service** — implement the scoring model (genre 30%, rating 25%, social proof 15%, author 15%, vibe 10%, anti-preference −5%) once book metadata is available from OpenLibrary enrichment.

8. **WebSocket scan streaming** — replace the 3 s poll with the `GET /scans/{id}/stream` SSE/WS endpoint specified in the API design. Better UX and reduces unnecessary requests.

### Lower Priority

9. **GPU Dockerfile variant** — add a `Dockerfile.gpu` that installs the CUDA-enabled torch wheel and sets `TROCR_DEVICE=cuda`. Reduces OCR time from ~10 s/strip to <1 s/strip on a consumer GPU.

10. **Next.js frontend** — migrate the vanilla JS webapp to the Next.js 14 App Router structure defined in `docs/frontend.md` once the API is stable and multi-user auth is in place.

11. **Observability** — add the Prometheus metrics, structured JSON logging, and OpenTelemetry tracing instrumentation specified in `docs/observability.md`.

12. **Kubernetes Helm chart** — once the service is stable, the Helm chart structure in `docs/infrastructure.md` provides the path from Docker Compose to EKS/GKE with zero code changes.
