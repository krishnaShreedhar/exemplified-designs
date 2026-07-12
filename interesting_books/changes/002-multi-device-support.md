# 002 — Multi-Device Compute Support (CPU / CUDA / MPS)

**Date:** 2026-04-12  
**Branch:** main  
**Status:** Completed

---

## What Changed

Added three-way compute device support so the same codebase runs on any hardware:

| Device | Hardware | Trigger |
|---|---|---|
| `cpu` | Any host (default) | `TORCH_DEVICE=cpu TROCR_DEVICE=cpu` |
| `cuda` | Linux + NVIDIA GPU | `docker compose -f docker-compose.yml -f docker-compose.cuda.yml up --build` |
| `mps` | Apple Silicon M-series (native only) | `TROCR_DEVICE=mps uvicorn app.main:app ...` |

### Files modified

- **`services/api/app/services/ocr_service.py`** — `load_model()` now resolves the effective device at startup with graceful fallback to CPU; `_infer()` uses `.to(self._device)` uniformly instead of device-specific branches.
- **`services/api/Dockerfile`** — Added `ARG TORCH_DEVICE=cpu`; conditional `pip install` picks the right wheel: CPU-only (~250 MB), CUDA 12.1 (~2 GB), or standard with MPS.
- **`docker-compose.yml`** — Passes `TORCH_DEVICE` as a build arg to the api service.
- **`.env.example`** — Documents all three modes with a quick-reference table and MPS Docker caveat.

### Files added

- **`docker-compose.cuda.yml`** — Docker Compose override that enables the NVIDIA GPU device reservation and sets the CUDA wheel + runtime device. Applied with `-f docker-compose.cuda.yml`.

---

## MPS (Apple Silicon) Caveat

Docker Desktop on macOS runs containers inside a Linux VM. The Linux kernel has no access to the host's Metal GPU, so `torch.backends.mps.is_available()` returns `False` inside any container. The code logs a warning and falls back to CPU automatically — no crash, no manual intervention needed.

To actually leverage the M4 Max GPU today, run the API process **natively** (outside Docker):

```bash
cd services/api
pip install torch torchvision   # standard wheel includes MPS
pip install -r requirements.txt
DATA_DIR=../../data \
  TROCR_DEVICE=mps \
  HF_HOME=../../data/.hf_cache \
  uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The webapp container can still run in Docker and proxy to this native API process by setting `API_HOST=host.docker.internal` in `.env`.

Docker GPU passthrough for Apple Silicon (via `--device` flags or a future Docker Desktop feature) is tracked upstream; when it becomes available, the `mps` code path will work inside containers without any changes to this codebase.

---

## Recommended Next Step

Add a native-run `Makefile` target that starts the API outside Docker with `TROCR_DEVICE=mps` and the webapp in Docker with `API_HOST=host.docker.internal`, providing a one-command M4 Max development workflow.
