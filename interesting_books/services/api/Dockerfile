FROM python:3.11-slim

WORKDIR /app

# System dependencies
# libgomp1     — OpenMP, required by PyTorch CPU/CUDA kernels
# libjpeg-dev  — required by Pillow for JPEG decoding
# libpng-dev   — required by Pillow for PNG decoding
# curl         — used by the Docker healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libjpeg-dev \
    libpng-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# ── Compute device selection ──────────────────────────────────────────────────
# Set at build time via --build-arg TORCH_DEVICE=<value> or the
# TORCH_DEVICE variable in .env (read by docker-compose).
#
#   cpu   — CPU-only wheel (~250 MB).  Works on any host.  Default.
#   cuda  — CUDA 12.1 wheel (~2 GB).  Requires NVIDIA Container Toolkit.
#           Use docker-compose.cuda.yml override to enable the GPU device.
#   mps   — Standard PyTorch wheel; Metal Performance Shaders support is
#           built in.  Useful when running the API *natively* on Apple
#           Silicon (M1/M2/M3/M4).  Docker containers on macOS run inside
#           a Linux VM that cannot access the Metal GPU — the code detects
#           this at runtime and falls back to CPU automatically.
ARG TORCH_DEVICE=cpu

COPY requirements.txt .

RUN if [ "$TORCH_DEVICE" = "cpu" ]; then \
        pip install --no-cache-dir torch torchvision \
            --index-url https://download.pytorch.org/whl/cpu; \
    elif [ "$TORCH_DEVICE" = "cuda" ]; then \
        pip install --no-cache-dir torch torchvision \
            --index-url https://download.pytorch.org/whl/cu121; \
    else \
        # mps and any future backend: use the standard PyTorch wheel
        # which includes all non-CUDA backends.
        pip install --no-cache-dir torch torchvision; \
    fi

# Install remaining Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
