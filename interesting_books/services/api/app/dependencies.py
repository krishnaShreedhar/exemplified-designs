"""
Dependency providers for FastAPI Depends().

All singletons are created once and reused across requests.
Swap any provider here to change the implementation without touching routers.
"""

from functools import lru_cache

from app.config import Settings, get_settings
from app.services.csv_repository import CsvRepository
from app.services.ocr_service import OcrService
from app.services.scan_service import ScanService
from app.services.storage_service import StorageService


@lru_cache
def get_csv_repository() -> CsvRepository:
    s = get_settings()
    return CsvRepository(scans_csv=s.scans_csv, results_dir=s.results_dir)


@lru_cache
def get_storage_service() -> StorageService:
    return StorageService(upload_dir=get_settings().upload_dir)


@lru_cache
def get_ocr_service() -> OcrService:
    s = get_settings()
    return OcrService(
        model_name=s.trocr_model,
        device=s.trocr_device,
        hf_home=s.hf_home,
        strip_count=s.ocr_strip_count,
    )


@lru_cache
def get_scan_service() -> ScanService:
    return ScanService(
        storage=get_storage_service(),
        repo=get_csv_repository(),
        ocr=get_ocr_service(),
        settings=get_settings(),
    )
