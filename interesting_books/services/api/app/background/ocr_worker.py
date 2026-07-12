"""
ocr_worker — background job that runs TrOCR on a shelf image and stores results.

This function is enqueued via FastAPI BackgroundTasks (runs in a threadpool
worker after the HTTP response is sent).

Production upgrade path: replace the BackgroundTasks call in ScanService with
a Kafka producer.send("scan.submitted", ...) and move this function into a
standalone consumer service that reads from that topic.  The function signature
stays the same; the delivery mechanism changes.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

from app.models.scan import ScanStatus
from app.services.csv_repository import CsvRepository
from app.services.ocr_service import OcrService

logger = logging.getLogger(__name__)


def process_scan(scan_id: str, image_path: Path, repo: CsvRepository, ocr: OcrService) -> None:
    """Extract books from the image and persist results.  Never raises — errors
    are recorded in the scan row so the UI can surface them.
    """
    try:
        repo.update_scan(scan_id, status=ScanStatus.processing)
        logger.info("OCR started for scan %s (%s)", scan_id, image_path.name)

        books = ocr.run_ocr_on_image(image_path)

        # Prepare rows for CSV (add scan_id foreign key)
        result_rows = [
            {
                "scan_id": scan_id,
                "crop_index": b["crop_index"],
                "raw_title": b["raw_title"],
                "raw_author": b["raw_author"],
                "ocr_confidence": b["ocr_confidence"],
            }
            for b in books
        ]
        repo.write_results(scan_id, result_rows)

        completed_at = datetime.now(timezone.utc).isoformat()
        repo.update_scan(
            scan_id,
            status=ScanStatus.completed,
            completed_at=completed_at,
            book_count=len(books),
        )
        logger.info("OCR completed for scan %s — %d books found", scan_id, len(books))

    except Exception:
        logger.exception("OCR failed for scan %s", scan_id)
        repo.update_scan(
            scan_id,
            status=ScanStatus.failed,
            error="OCR processing error — check API logs for details",
        )
