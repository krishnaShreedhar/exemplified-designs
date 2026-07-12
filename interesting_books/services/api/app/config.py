from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Paths (absolute inside the container; bound to the host data volume)
    data_dir: Path = Path("/data")
    upload_dir: Path = Path("/data/uploads")
    results_dir: Path = Path("/data/results")
    scans_csv: Path = Path("/data/scans.csv")

    # Upload validation
    max_upload_bytes: int = 20 * 1024 * 1024  # 20 MB
    allowed_extensions: str = "jpg,jpeg,png"

    # HuggingFace / OCR
    hf_home: str = "/data/.hf_cache"
    trocr_model: str = "microsoft/trocr-base-printed"
    trocr_device: str = "cpu"
    ocr_strip_count: int = 12

    # Logging
    log_level: str = "INFO"

    @property
    def allowed_ext_set(self) -> set[str]:
        return {e.lower().lstrip(".") for e in self.allowed_extensions.split(",")}

    model_config = {"env_file": ".env", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
