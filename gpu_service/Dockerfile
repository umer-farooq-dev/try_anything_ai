# gpu_service image for our own NVIDIA GPU server (ADR-015, OQ-4 self-hosted). Build on the server:
#   docker build -t tryanything-gpu .   then see README.md for the run command and TRELLIS.
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 UV_LINK_MODE=copy
RUN apt-get update -q && apt-get install -y -q --no-install-recommends \
        python3.11 python3.11-venv python3-pip git curl libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && python3.11 -m pip install --no-cache-dir uv==0.11.28

WORKDIR /srv/gpu
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --extra ml --python python3.11
COPY app ./app
COPY scripts ./scripts

# The service holds no credentials besides GPU_SHARED_SECRET (set at run time, never baked in).
RUN useradd --create-home gpu && chown -R gpu /srv/gpu
USER gpu
EXPOSE 8080
HEALTHCHECK NONE
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
