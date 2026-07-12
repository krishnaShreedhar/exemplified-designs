from enum import Enum
from typing import Optional

from pydantic import BaseModel


class ScanStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class ScanRecord(BaseModel):
    scan_id: str
    status: ScanStatus
    filename: str
    submitted_at: str
    completed_at: Optional[str] = None
    book_count: Optional[int] = None
    error: Optional[str] = None


class BookResult(BaseModel):
    crop_index: int
    raw_title: str
    raw_author: str
    ocr_confidence: float


class ScanSubmitResponse(BaseModel):
    scan_id: str
    status: ScanStatus
    poll_url: str


class ScanDetailResponse(BaseModel):
    scan_id: str
    status: ScanStatus
    filename: str
    submitted_at: str
    completed_at: Optional[str] = None
    book_count: Optional[int] = None
    error: Optional[str] = None
    books: Optional[list[BookResult]] = None
