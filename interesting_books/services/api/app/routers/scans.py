from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status

from app.config import Settings, get_settings
from app.dependencies import get_scan_service
from app.models.scan import ScanDetailResponse, ScanSubmitResponse
from app.services.scan_service import ScanService

router = APIRouter(prefix="/scans", tags=["scans"])


def _validate_upload(file: UploadFile, settings: Settings) -> None:
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in settings.allowed_ext_set:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '.{ext}'. Allowed: {settings.allowed_extensions}",
        )


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=ScanSubmitResponse)
async def submit_scan(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="Shelf photo (JPEG or PNG)"),
    svc: ScanService = Depends(get_scan_service),
    settings: Settings = Depends(get_settings),
):
    """Upload a shelf photo and start an async OCR job.
    Returns 202 immediately with a scan_id.  Poll GET /scans/{scan_id} for results.
    """
    _validate_upload(file, settings)
    return await svc.create_scan(file, background_tasks)


@router.get("", response_model=list[dict])
def list_scans(svc: ScanService = Depends(get_scan_service)):
    """Return all scans, newest first."""
    return svc.list_scans()


@router.get("/{scan_id}", response_model=ScanDetailResponse)
def get_scan(scan_id: str, svc: ScanService = Depends(get_scan_service)):
    """Return scan metadata and, when completed, the list of detected books."""
    result = svc.get_scan(scan_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return result
