# Build from the repo root:  docker build -f worker/Dockerfile -t rush-studio-worker .
# CUDA 12.8 runtime + PyTorch. Azure Container Apps serverless GPUs move from CUDA 12.x to 13.x
# region by region during 2026; this image carries its own CUDA runtime, so it keeps working on either driver.
FROM pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/models/hf HF_HUB_ENABLE_HF_TRANSFER=1 \
    MODELS_DIR=/models
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY worker/requirements.txt /tmp/req.txt
RUN pip install --no-cache-dir -r /tmp/req.txt
COPY studio_common/ /srv/studio_common/
COPY worker/ /srv/worker/
COPY scripts/ /srv/scripts/
WORKDIR /srv/worker
ENV PYTHONPATH=/srv:/srv/worker
CMD ["python", "worker.py"]
