"""
ScanService — orchestrates the scan lifecycle: upload → CSV record → background OCR.

This is the primary use-case layer.  Routers call this; nothing in this module
knows about HTTP or CSV format — it delegates to StorageService, CsvRepository,
and the background worker.
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import BackgroundTasks, UploadFile

from app.background.ocr_worker import process_scan
from app.config import Settings
from app.models.scan import ScanDetailResponse, ScanStatus, ScanSubmitResponse
from app.services.csv_repository import CsvRepository
from app.services.ocr_service import OcrService
from app.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class ScanService:
    def __init__(
        self,
        storage: StorageService,
        repo: CsvRepository,
        ocr: OcrService,
        settings: Settings,
    ) -> None:
        self._storage = storage
        self._repo = repo
        self._ocr = ocr
        self._settings = settings

    async def create_scan(
        self, file: UploadFile, background_tasks: BackgroundTasks
    ) -> ScanSubmitResponse:
        scan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        # Persist the uploaded image
        file_path = await self._storage.save_upload(scan_id, file)

        # Write the initial pending record
        self._repo.write_scan({
            "scan_id": scan_id,
            "status": ScanStatus.pending,
            "filename": file.filename or "upload",
            "submitted_at": now,
            "completed_at": "",
            "book_count": "",
            "error": "",
        })

        # Enqueue background OCR job
        # Production upgrade: replace with kafka_producer.send("scan.submitted", ...)
        background_tasks.add_task(
            process_scan,
            scan_id=scan_id,
            image_path=file_path,
            repo=self._repo,
            ocr=self._ocr,
        )

        logger.info("Scan %s created for file '%s'", scan_id, file.filename)
        return ScanSubmitResponse(
            scan_id=scan_id,
            status=ScanStatus.pending,
            poll_url=f"/scans/{scan_id}",
        )

    def list_scans(self) -> list[dict]:
        return self._repo.read_all_scans()

    def get_scan(self, scan_id: str) -> ScanDetailResponse | None:
        row = self._repo.read_scan(scan_id)
        if row is None:
            return None

        response = ScanDetailResponse(
            scan_id=row["scan_id"],
            status=ScanStatus(row["status"]),
            filename=row["filename"],
            submitted_at=row["submitted_at"],
            completed_at=row.get("completed_at") or None,
            book_count=int(row["book_count"]) if row.get("book_count") else None,
            error=row.get("error") or None,
        )

        if response.status == ScanStatus.completed:
            raw = self._repo.read_results(scan_id) or []
            response.books = [
                {
                    "crop_index": int(r["crop_index"]),
                    "raw_title": r["raw_title"],
                    "raw_author": r["raw_author"],
                    "ocr_confidence": float(r["ocr_confidence"]),
                }
                for r in raw
            ]

        return response
