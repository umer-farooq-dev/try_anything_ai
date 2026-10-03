# gpu_service — our own AI server

Runs the open-source models on our GPU server; nothing calls a third-party AI API (OQ-4, ADR-015).

| Endpoint | Model | Needs |
|---|---|---|
| `POST /v1/bg-remove` | rembg (u2net) | CPU works, GPU faster |
| `POST /v1/image-to-3d` | Microsoft TRELLIS | NVIDIA GPU, ~16 GB+ VRAM |
| `POST /v1/vton` | a dress try-on model with a commercial licence (not chosen yet: needs the GPU) | NVIDIA GPU |
| `GET /healthz` | lists loaded models | — |

Every request is signed by Django (HMAC-SHA256, `X-GPU-Timestamp` ± 300 s). Inputs/outputs are signed storage
URLs, so this server holds no database or storage credentials.

## Run on the server
1. NVIDIA driver + Docker + NVIDIA Container Toolkit installed (`nvidia-smi` works).
2. `docker build -t tryanything-gpu .`
3. TRELLIS (photo → 3D): run `scripts/install_trellis.sh` inside the container with `TRELLIS_COMMIT=<tested commit>`,
   then commit that container as the image you run (or bake it into a derived Dockerfile).
4. Start, with a long random secret (32+ characters):
   `docker run -d --gpus all -p 8080:8080 -e GPU_SHARED_SECRET=... -e GPU_3D_REVISION=<commit> --restart unless-stopped tryanything-gpu`
   Put it behind HTTPS (reverse proxy) and allow only the app servers' IPs.
5. Control console → System settings → **GPU server**: address + the same secret → Active → **Test connection**.
6. Control console → 3D assets → **AI model licences**: add each model with its code and weights licences, tick
   commercial use only after checking, and mark it active. Unlisted models are refused.

## Environment
| Variable | Default | Meaning |
|---|---|---|
| `GPU_SHARED_SECRET` | — (required) | shared with the console's GPU server page |
| `GPU_BG_MODEL` | `u2net` | rembg model name |
| `GPU_3D_MODEL` | `microsoft/TRELLIS-image-large` | TRELLIS weights |
| `GPU_3D_REVISION` | — | the pinned commit/revision, reported as version/checksum |
| `GPU_3D_TEXTURE` | `1024` | GLB texture size |
| `GPU_FAKE` | — | `1` = echo runners (tests only) |
