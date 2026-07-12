"""
StorageService — file I/O abstraction over the local bind-mounted volume.

Production upgrade path: replace with an S3-backed implementation.
The public interface (save_upload / get_upload_path) stays identical so
callers don't change.
"""

from pathlib import Path
from typing import Optional

from fastapi import UploadFile


class StorageService:
    def __init__(self, upload_dir: Path) -> None:
        self._upload_dir = upload_dir
        self._upload_dir.mkdir(parents=True, exist_ok=True)

    async def save_upload(self, scan_id: str, file: UploadFile) -> Path:
        """Persist the uploaded file and return its absolute path."""
        suffix = Path(file.filename or "upload").suffix or ".jpg"
        file_path = self._upload_dir / f"{scan_id}{suffix}"
        content = await file.read()
        file_path.write_bytes(content)
        return file_path

    def get_upload_path(self, scan_id: str) -> Optional[Path]:
        """Return the path of a previously saved upload, or None."""
        for suffix in (".jpg", ".jpeg", ".png"):
            path = self._upload_dir / f"{scan_id}{suffix}"
            if path.exists():
                return path
        return None
