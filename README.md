# RUSH Studio

A private, Higgsfield-style image and video generator for RUSH content, running open models from
Hugging Face on your own Azure subscription. GPUs scale to zero when nothing is rendering.

```
Browser (Arabic RTL UI, RUSH brand)
   │  X-API-Key
   ▼
api  (Container Apps, CPU, FastAPI + React build)
   │  job record ─────────► Table Storage  (history)
   │  work item  ─────────► Queue Storage  gpu-video / gpu-image
   │  uploads    ─────────► Blob Storage   (media, SAS links, no public access)
   ▼
GPU worker: spot A100 scale set, 0..1 machines, started by the API, stops itself when idle
            (or Container Apps serverless A100 with gpuMode=serverless)
   │  weights from Azure Files /models/hf (filled once by the model-sync job)
   │  LoRAs from /models/loras
   └─ diffusers pipeline ─► ffmpeg finish (audio mux, upscale, interpolation) ─► Blob
```

## What's in here

| Path | What |
|---|---|
| `studio_common/` | Shared job schema, model catalog + RUSH presets, storage backends (local SQLite/files and Azure Blob/Queue/Table) |
| `api/` | FastAPI: jobs, uploads, draft -> approve -> final, retry, daily GPU cap; serves the web UI |
| `web/` | React + TypeScript UI in Arabic: video from image/text, image, edit, presets, LoRAs, history, approve-to-final |
| `worker/` | GPU worker: queue loop with heartbeat and retries, model manager, LoRA loading, ffmpeg finishing, MOCK mode |
| `scripts/sync_models.py` | Downloads the catalog models to the shared cache |
| `infra/main.bicep` | Whole platform as code (compiles with Bicep 0.50) |
| `infra/deploy.sh` | One-command deploy (builds images in ACR, no local Docker needed) |
| `infra/training-vm.bicep` | Spot A100/H100 VM for LoRA training, SSH only from your IP, auto-shutdown |
| `training/` | Dataset prep, ai-toolkit configs (RUSH style on Wan 2.2, character on Z-Image), LoRA install |
| `docs/` | Model comparison, Azure cost, improvement plan |
| `tests/smoke_test.py` | End-to-end test: image, image-to-video draft, approve -> final, validation |

## Models (see docs/models.md)
- Video: **Wan 2.2 I2V/T2V 14B** (Apache 2.0) for quality, **Wan 2.2 5B** for speed, **LTX-2.5** (experimental, with audio; free under $10M revenue).
- Image: **Z-Image Turbo** (fast), **Qwen-Image 2512** (text in images), **Qwen-Image-Edit 2511** (edits). All Apache 2.0.

## Run locally (no GPU, mock renders)
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r api/requirements.txt httpx
cd web && npm ci && npm run build && cp -r dist ../api/web_dist && cd ..
export STORAGE_BACKEND=local MOCK_INFERENCE=1 DATA_DIR=$PWD/.studio-data MODELS_DIR=$PWD/.models PYTHONPATH=$PWD
(cd api && uvicorn app.main:app --port 8000) &
(cd worker && PYTHONPATH=$PWD/..:$PWD python worker.py) &
python tests/smoke_test.py http://localhost:8000
```
Or `docker compose up --build`.

## Deploy to Azure (creates billable resources)
Default: resource group `rush-studio`, East US, **spot A100 that turns itself off** (~$70/month at RUSH volume, see docs/azure-cost.md).
```bash
az login
az account set --subscription "<subscription name or id>"
./infra/deploy.sh --yes
```
The script prints a login key once: save it. It needs at least 24 "Total Regional Spot vCPUs" quota in East US
and Owner rights (it creates role assignments). For the Container Apps serverless A100 instead: `--gpu-mode serverless`.

Preview with no changes:
```bash
az group create -n rush-studio -l eastus   # an empty group costs nothing
az deployment group what-if -g rush-studio -f infra/main.bicep -p studioApiKey=x
```

UI preview without any backend: `cd web && VITE_DEMO=1 npx vite build` builds a demo with sample data.

## Operating notes
- **Draft first.** Every job starts as a 480p draft. "اعتماد ورندر نهائي" re-renders the same seed and settings at full quality.
- **First job of the day waits** for a GPU replica to start and load weights (a few minutes). The replica stays warm for `gpuCooldownSeconds` (10 min) after the queue empties.
- **Daily cap**: the API refuses jobs past `DAILY_GPU_MINUTES_CAP` estimated minutes.
- **Security**: one shared API key; media is private and served by time-limited SAS links; the data storage account has keys disabled. For more than one user, put Entra ID auth (Container Apps built-in auth) in front of the API.
- **Things to verify on first real deploy**: LTX-2.5 call signature (diffusers main), LTX audio sample rate, Wan 2.2 lightx2v LoRA loading into both experts, and real GPU minutes per job (update `est_gpu_minutes` in `studio_common/catalog.py`).
- **Tear down**: `./infra/teardown.sh rush-studio` deletes everything, media and weights included.
