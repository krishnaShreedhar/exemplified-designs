import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.dependencies import get_ocr_service
from app.routers import health, scans

settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────────────────────────────────────
    # Ensure all data directories exist before any request arrives.
    for path in (settings.upload_dir, settings.results_dir):
        path.mkdir(parents=True, exist_ok=True)

    # Load TrOCR model eagerly so the first scan request isn't slow.
    # On first boot this downloads ~334 MB to HF_HOME (which is the data volume,
    # so subsequent boots load from the local cache).
    ocr = get_ocr_service()
    ocr.load_model()

    # Recovery: reset any scans that were stuck in 'processing' at shutdown
    # (e.g. container was killed mid-OCR).
    _recover_stale_scans()

    logger.info("API ready")
    yield
    # ── Shutdown ─────────────────────────────────────────────────────────────
    logger.info("API shutting down")


def _recover_stale_scans() -> None:
    """Reset processing → pending so they can be re-submitted by the user."""
    from app.dependencies import get_csv_repository
    from app.models.scan import ScanStatus

    repo = get_csv_repository()
    stale = [r for r in repo.read_all_scans() if r.get("status") == ScanStatus.processing]
    for row in stale:
        repo.update_scan(row["scan_id"], status=ScanStatus.pending)
        logger.warning("Recovered stale scan %s → pending", row["scan_id"])


app = FastAPI(
    title="Interesting Books API",
    version="0.1.0-poc",
    description="OCR-powered book detection from shelf photos.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    # For the PoC the webapp is on the same host; restrict in production.
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(scans.router)


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url)
    # RFC 7807 Problem Details format — matches the production API error shape.
    return JSONResponse(
        status_code=500,
        content={
            "type": "about:blank",
            "title": "Internal Server Error",
            "status": 500,
            "detail": str(exc),
        },
    )
