"""
OcrService — TrOCR-based text extraction from shelf-photo strips.

Architecture
────────────
Books on a shelf are typically photographed with spines vertical, so the text
runs top-to-bottom rather than left-to-right.  The strategy for the PoC is:

  1. Split the full shelf image into N vertical strips (one per expected book).
  2. Rotate each strip 90 ° counter-clockwise so the spine text becomes
     standard left-to-right horizontal text.
  3. Run microsoft/trocr-base-printed on each rotated strip.
  4. Parse the resulting string into (raw_title, raw_author) using a simple
     heuristic (delimiter split or first/second line).

Production upgrade path: replace step 1 with DETR bounding-box detection so
each strip is a precisely cropped spine rather than a fixed-width slice.
The public interface (load_model / run_ocr_on_image) stays the same.
"""

import logging
import os
from pathlib import Path
from typing import Optional

from PIL import Image, ImageEnhance

logger = logging.getLogger(__name__)


class OcrService:
    def __init__(self, model_name: str, device: str, hf_home: str, strip_count: int) -> None:
        self._model_name = model_name
        self._device = device
        self._hf_home = hf_home
        self._strip_count = strip_count
        self._processor = None
        self._model = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def load_model(self) -> None:
        """Download (on first boot) and load the TrOCR model.
        Called once from the FastAPI lifespan so the first request is not slow.
        """
        os.environ["HF_HOME"] = self._hf_home
        os.environ["TRANSFORMERS_CACHE"] = self._hf_home

        import torch
        requested = self._device
        logger.info("Loading TrOCR model '%s' (requested device: %s)", self._model_name, requested)

        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        self._processor = TrOCRProcessor.from_pretrained(self._model_name)
        self._model = VisionEncoderDecoderModel.from_pretrained(self._model_name)
        self._model.eval()

        # Resolve the effective device, falling back to CPU when the
        # requested accelerator is not available in this environment.
        if requested == "cuda":
            if torch.cuda.is_available():
                self._device = "cuda"
                logger.info("CUDA device: %s", torch.cuda.get_device_name(0))
            else:
                logger.warning("TROCR_DEVICE=cuda but CUDA not available; falling back to cpu")
                self._device = "cpu"

        elif requested == "mps":
            # MPS = Metal Performance Shaders (Apple Silicon M-series).
            # Available when running natively on macOS; Docker containers on
            # macOS run inside a Linux VM and cannot reach the Metal GPU —
            # mps.is_available() returns False there and we fall back to CPU.
            if torch.backends.mps.is_available():
                self._device = "mps"
                logger.info("MPS (Apple Silicon GPU) available — using Metal backend")
            else:
                logger.warning(
                    "TROCR_DEVICE=mps but MPS not available "
                    "(Docker on macOS uses a Linux VM without Metal access); "
                    "falling back to cpu"
                )
                self._device = "cpu"

        # Move the model to the effective device
        if self._device != "cpu":
            self._model = self._model.to(self._device)

        logger.info("TrOCR model loaded on effective device: %s", self._device)

    # ── Public API ────────────────────────────────────────────────────────────

    def run_ocr_on_image(self, image_path: Path) -> list[dict]:
        """Return a list of book dicts extracted from the shelf image.

        Each dict has keys: crop_index, raw_title, raw_author, ocr_confidence.
        """
        if self._model is None:
            raise RuntimeError("OcrService.load_model() must be called before run_ocr_on_image()")

        image = Image.open(image_path).convert("RGB")
        image = self._enhance(image)

        strips = self._slice_into_strips(image)
        logger.info("Processing %d strips from %s", len(strips), image_path.name)

        books = []
        for idx, strip in enumerate(strips):
            # Rotate CCW 90 ° → spine text becomes horizontal
            rotated = strip.rotate(90, expand=True)
            text = self._infer(rotated)
            if text:
                title, author = _parse_title_author(text)
                books.append({
                    "crop_index": idx,
                    "raw_title": title,
                    "raw_author": author,
                    "ocr_confidence": 1.0,  # TrOCR beam decode; no token-level score in PoC
                })
                logger.debug("Strip %d → title=%r author=%r", idx, title, author)

        logger.info("Extracted %d book entries from %s", len(books), image_path.name)
        return books

    # ── Internal helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _enhance(image: Image.Image) -> Image.Image:
        image = ImageEnhance.Contrast(image).enhance(1.5)
        image = ImageEnhance.Sharpness(image).enhance(1.8)
        return image

    def _slice_into_strips(self, image: Image.Image) -> list[Image.Image]:
        width, height = image.size
        n = self._strip_count
        strip_width = max(1, width // n)
        strips = []
        for i in range(n):
            left = i * strip_width
            right = min(left + strip_width, width)
            strips.append(image.crop((left, 0, right, height)))
        return strips

    def _infer(self, image: Image.Image) -> Optional[str]:
        try:
            import torch
            pixel_values = self._processor(
                image, return_tensors="pt"
            ).pixel_values.to(self._device)   # works for cpu / cuda / mps
            with torch.no_grad():
                ids = self._model.generate(pixel_values, max_new_tokens=64)
            text = self._processor.batch_decode(ids, skip_special_tokens=True)[0].strip()
            return text if len(text) >= 3 else None
        except Exception:
            logger.exception("TrOCR inference error on strip")
            return None


def _parse_title_author(text: str) -> tuple[str, str]:
    """Heuristic split of OCR text into (title, author)."""
    # Explicit delimiters
    for sep in (" by ", " / ", " | ", " — ", " - "):
        lower = text.lower()
        if sep.lower() in lower:
            idx = lower.index(sep.lower())
            return text[:idx].strip(), text[idx + len(sep):].strip()

    # Multi-line: first line = title, second = author
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 2:
        return lines[0], lines[1]

    return text.strip(), ""
