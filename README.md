<div align="center">

<img src="docs/assets/hero.png" alt="RUSH Studio: prompt, 480p draft, approve, final render" width="100%" />

# RUSH Studio

**A self-hosted, Higgsfield-style AI image & video studio that runs open models on your own Azure subscription.**
Arabic-first UI, draft-to-final workflow, your own brand LoRAs, and a spot A100 that switches itself off when idle.

[![Live demo](https://img.shields.io/badge/demo-live-FFF500?style=for-the-badge&labelColor=000)](https://m7mdrf3t.github.io/rush-studio/)
[![CI](https://img.shields.io/github/actions/workflow/status/m7mdrf3t/rush-studio/ci.yml?branch=main&style=for-the-badge&label=CI&labelColor=000)](https://github.com/m7mdrf3t/rush-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-FFF500?style=for-the-badge&labelColor=000)](LICENSE)

![Python](https://img.shields.io/badge/Python-3.12-111?logo=python&logoColor=FFF500)
![FastAPI](https://img.shields.io/badge/FastAPI-111?logo=fastapi&logoColor=FFF500)
![React](https://img.shields.io/badge/React_19-111?logo=react&logoColor=FFF500)
![TypeScript](https://img.shields.io/badge/TypeScript-111?logo=typescript&logoColor=FFF500)
![Diffusers](https://img.shields.io/badge/🤗_Diffusers-111)
![Azure](https://img.shields.io/badge/Azure-Container_Apps_·_Spot_GPU-111?logo=microsoftazure&logoColor=FFF500)
![Bicep](https://img.shields.io/badge/IaC-Bicep-111)

[**Try the demo →**](https://m7mdrf3t.github.io/rush-studio/) · [Quick start](#-quick-start) · [Deploy](#%EF%B8%8F-deploy-to-azure) · [Models](#-models) · [العربي](#-بالعربي)

</div>

---

## ✨ Why

Hosted AI video platforms charge per credit, keep your brand style in their black box, and make you pay full price for every experiment. RUSH Studio flips that:

- **Cheap experiments.** Every job starts as a **480p draft** (4-step distilled sampling). Only the drafts you approve get re-rendered at full quality, **with the same seed**, so the final looks like the draft you picked.
- **Your look, every time.** Train **LoRAs** on your brand style and recurring characters, then tick them in the UI.
- **Pay only while rendering.** The GPU is a **spot A100 80GB** that the API turns on when a job is queued and that turns **itself off** after 10 idle minutes.
- **Open, commercial-friendly models.** Wan 2.2, Z-Image and Qwen-Image are Apache-2.0; licences are listed per model in the UI.
- **Built for Arabic creators.** Full RTL interface, mobile-first, with English-friendly prompting.

## 🖥️ The interface

The [live demo](https://m7mdrf3t.github.io/rush-studio/) runs the real UI against a fake in-browser API with sample data, so anyone can click through it without a backend or GPU.

| Create | Library | Review & approve |
|---|---|---|
| Pick a job type (animate an image, text-to-video, image, edit), a style preset, upload a first frame or write a prompt. The button shows the draft and final cost before you send. | Every job with live status, GPU time and cost; filters for running, video, images and finals. | Watch the draft, then **Approve → final** at the same seed, download, make a variant, animate an image, or edit the prompt. |

The header shows whether the GPU machine is **off / starting / running** and today's spend against a daily GPU cap.

## 🏗️ Architecture

```mermaid
flowchart LR
    U[Browser<br/>React · RTL · mobile] -- X-API-Key --> API[api<br/>FastAPI on Container Apps<br/>scales to zero]
    API -- job record --> T[(Table Storage<br/>history)]
    API -- work item --> Q[(Queue Storage<br/>gpu-video · gpu-image)]
    API -- uploads / SAS links --> B[(Blob Storage<br/>media)]
    API -- "capacity 0 → 1" --> V[Spot A100 VM scale set<br/>0..1 machines]
    V -- pulls jobs --> Q
    V -- weights --> F[(Azure Files<br/>/models: HF cache + LoRAs)]
    V -- results --> B
    V -- "idle 10 min → capacity 0" --> V
```

- **No secrets in the app.** Storage uses managed identity with keys disabled; media is served by short-lived user-delegation SAS links.
- **Crash-safe jobs.** The worker heartbeats its queue message; if a spot machine is evicted mid-render, the job reappears and runs again.
- **Guard rails.** A daily GPU-minute cap in the API, and a 15-minute cooldown between machine starts so a broken boot can't loop.
- **Two GPU modes.** `spot` (default, cheapest) or `serverless` (Azure Container Apps serverless A100, faster cold start).

## 🧠 Models

| Model | Use | Licence |
|---|---|---|
| **Wan 2.2 I2V / T2V A14B** | Highest-quality video, image-to-video and text-to-video, 480p / 720p | Apache-2.0 |
| **Wan 2.2 TI2V-5B** | Fast video drafts and b-roll | Apache-2.0 |
| **LTX-2.5 22B** *(experimental)* | Video with synchronized audio, up to 1080p | LTX-2.x Community Licence |
| **Z-Image Turbo** | Very fast images and first frames, 8 steps | Apache-2.0 |
| **Qwen-Image 2512** | Images with text inside them | Apache-2.0 |
| **Qwen-Image-Edit 2511** | Instruction-based editing | Apache-2.0 |

Adding a model is one entry in [`studio_common/catalog.py`](studio_common/catalog.py). Details, VRAM needs and an honest comparison with hosted platforms: [docs/models.md](docs/models.md).

## 🚀 Quick start

Run the whole stack locally **without a GPU**. The worker draws labelled test patterns instead of calling a model.

```bash
git clone https://github.com/m7mdrf3t/rush-studio && cd rush-studio
docker compose up --build        # → http://localhost:8000
```

Or without Docker:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r api/requirements.txt httpx
(cd web && npm ci && npm run build && cp -r dist ../api/web_dist)
export STORAGE_BACKEND=local MOCK_INFERENCE=1 DATA_DIR=$PWD/.studio-data MODELS_DIR=$PWD/.models PYTHONPATH=$PWD
(cd api && uvicorn app.main:app --port 8000) &
(cd worker && PYTHONPATH=$PWD/..:$PWD python worker.py) &
python tests/smoke_test.py http://localhost:8000      # end-to-end test
```

UI-only demo build: `cd web && VITE_DEMO=1 npx vite build`.

## ☁️ Deploy to Azure

One command. Images build inside Azure Container Registry, so Docker isn't needed.

```bash
az login
az account set --subscription "<subscription>"
./infra/deploy.sh --yes
```

It creates the resource group `rush-studio` in East US with spot GPU mode, builds the images, downloads the starter models and prints a login key once. You need Owner rights (the template creates role assignments) and at least **24 "Total Regional Spot vCPUs"** of quota; the script checks it. Preview first with `az deployment group what-if`. Cost breakdown: [docs/azure-cost.md](docs/azure-cost.md). Other hosts (fal, Modal, RunPod): [docs/hosting-options.md](docs/hosting-options.md).

## 🎨 Train your own look

`training/` has everything for LoRA fine-tuning with [ai-toolkit](https://github.com/ostris/ai-toolkit) on a spot A100 VM ([`infra/training-vm.bicep`](infra/training-vm.bicep)):

1. `prepare_dataset.py` cuts your clips (or photos) and makes a captions sheet.
2. Train a **style + camera LoRA** on Wan 2.2, or a **character LoRA** on Z-Image.
3. `install_lora.sh` uploads it and it appears in the UI.

The plan and the data you need: [docs/improvement-plan.md](docs/improvement-plan.md).

## 📁 Project layout

```
api/            FastAPI: jobs, uploads, draft → final, GPU launcher, daily cap; serves the UI
web/            React + TypeScript UI (Arabic RTL, mobile-first) + demo mode
worker/         GPU worker: queue loop, model manager, LoRAs, ffmpeg finishing, mock mode
studio_common/  Job schema, model catalog + presets, storage backends (local / Azure)
infra/          Bicep (platform + training VM), deploy and teardown scripts
training/       Dataset prep, ai-toolkit configs, LoRA install
scripts/        Model sync to the shared cache, demo catalog export
tests/          End-to-end smoke test
docs/           Models, costs, hosting options, improvement plan
```

## 🗺️ Roadmap

- [x] Draft → approve → final at the same seed
- [x] Spot A100 that scales to zero, with eviction-safe jobs
- [x] LoRA training kit and per-job LoRA mixing
- [x] Arabic RTL, mobile-first UI and a public demo
- [ ] Model-based video upscaling and RIFE frame interpolation
- [ ] "Continue from last frame" for longer clips
- [ ] Voice-over and music track muxing
- [ ] Multi-user sign-in with Entra ID

## 🇪🇬 بالعربي

**RUSH Studio** منصة شبه Higgsfield بتشتغل على اشتراك Azure بتاعك، بموديلات مفتوحة من Hugging Face.

- أي شغل بيبدأ **مسودة 480p** رخيصة، ولما تعجبك بتعمل النسخة النهائية بنفس الـ seed.
- بتدرّب **LoRA** على ستايل البراند والشخصيات بتاعتك، وتختارها من الواجهة.
- جهاز **A100 spot** بيصحى لما يجي شغل وبيطفي نفسه بعد 10 دقايق، فبتدفع وقت الرندر بس.
- الواجهة عربي بالكامل وبتشتغل كويس على الموبايل.

جرّب [الديمو](https://m7mdrf3t.github.io/rush-studio/)، أو انشرها على Azure بأمر واحد: `./infra/deploy.sh --yes`.

## License

[MIT](LICENSE). Model weights keep their own licences; check each model card before commercial use.
