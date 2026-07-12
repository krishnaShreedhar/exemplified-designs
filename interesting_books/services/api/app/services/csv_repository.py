"""
CsvRepository — thread-safe CSV persistence for scans and per-scan book results.

Design notes
────────────
• scans.csv is a single shared file written by both the FastAPI request handler
  (initial row) and the background OCR worker (status updates).  A FileLock
  serialises all writes to avoid torn rows.
• results/{scan_id}.csv is written once by the worker and read-only thereafter,
  so no lock is needed.
• The entire scans.csv is rewritten on every update (acceptable for PoC scale
  of ~100s of rows).  The production upgrade is to swap this class for a
  PostgresRepository with the same public interface.

Production upgrade path: replace with PostgresRepository.
Public interface: write_scan / update_scan / read_scan / read_all_scans /
                  write_results / read_results
"""

import csv
import logging
from pathlib import Path
from typing import Optional

from filelock import FileLock

logger = logging.getLogger(__name__)

_SCANS_COLUMNS = [
    "scan_id", "status", "filename",
    "submitted_at", "completed_at", "book_count", "error",
]
_RESULTS_COLUMNS = [
    "scan_id", "crop_index", "raw_title", "raw_author", "ocr_confidence",
]


class CsvRepository:
    def __init__(self, scans_csv: Path, results_dir: Path) -> None:
        self._scans_csv = scans_csv
        self._results_dir = results_dir
        self._lock = FileLock(str(scans_csv) + ".lock", timeout=10)

        results_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_scans_csv()

    # ── Scan CRUD ─────────────────────────────────────────────────────────────

    def write_scan(self, record: dict) -> None:
        """Append a new scan row."""
        with self._lock:
            with open(self._scans_csv, "a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=_SCANS_COLUMNS)
                writer.writerow(record)

    def update_scan(self, scan_id: str, **fields) -> None:
        """Update arbitrary fields on an existing scan row."""
        with self._lock:
            rows = self._read_all()
            found = False
            for row in rows:
                if row["scan_id"] == scan_id:
                    row.update(fields)
                    found = True
                    break
            if not found:
                logger.warning("update_scan: scan_id %s not found", scan_id)
                return
            self._write_all(rows)

    def read_scan(self, scan_id: str) -> Optional[dict]:
        """Return a single scan row or None."""
        with self._lock:
            rows = self._read_all()
        for row in rows:
            if row["scan_id"] == scan_id:
                return row
        return None

    def read_all_scans(self) -> list[dict]:
        """Return all scan rows, newest-first."""
        with self._lock:
            rows = self._read_all()
        return list(reversed(rows))

    # ── Results ───────────────────────────────────────────────────────────────

    def write_results(self, scan_id: str, results: list[dict]) -> None:
        """Write per-scan book results (overwrites if called again)."""
        path = self._results_dir / f"{scan_id}.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_RESULTS_COLUMNS)
            writer.writeheader()
            writer.writerows(results)
        logger.debug("Wrote %d results for scan %s", len(results), scan_id)

    def read_results(self, scan_id: str) -> Optional[list[dict]]:
        """Return book results for a completed scan, or None if not found."""
        path = self._results_dir / f"{scan_id}.csv"
        if not path.exists():
            return None
        with open(path, "r", newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _ensure_scans_csv(self) -> None:
        if not self._scans_csv.exists():
            with open(self._scans_csv, "w", newline="", encoding="utf-8") as fh:
                csv.DictWriter(fh, fieldnames=_SCANS_COLUMNS).writeheader()

    def _read_all(self) -> list[dict]:
        with open(self._scans_csv, "r", newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def _write_all(self, rows: list[dict]) -> None:
        with open(self._scans_csv, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_SCANS_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
