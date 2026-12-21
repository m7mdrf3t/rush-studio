#!/bin/bash
# RUSH Studio spot GPU worker: runs at boot on each spot A100 VM of the scale set.
# Placeholders (__X__) are filled in by infra/main.bicep. No secrets live in this file:
# everything is fetched with the VM's managed identity.
#
# Flow: install docker + NVIDIA runtime -> mount the models share -> pull the worker image ->
# run it until the queues are idle -> set the scale set back to 0 machines (stops the billing).
set -uo pipefail
exec > >(tee -a /var/log/rush-worker.log) 2>&1
echo "== rush worker boot $(date -u +%FT%TZ)"

CLIENT_ID="__CLIENT_ID__"
DATA_ACCOUNT="__DATA_ACCOUNT__"
MODELS_ACCOUNT="__MODELS_ACCOUNT__"
MODELS_ID="__MODELS_ID__"
ACR="__ACR__"
IMAGE="__IMAGE__"
VMSS_ID="__VMSS_ID__"
IDLE_SECONDS="__IDLE__"

token() {
  curl -s -H Metadata:true \
    "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=$1&client_id=$CLIENT_ID" |
    python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])'
}

scale_in() {
  echo "== scaling the GPU scale set to 0"
  local t sku
  t=$(token https://management.azure.com/) || return
  sku=$(curl -s -H "Authorization: Bearer $t" "https://management.azure.com${VMSS_ID}?api-version=2024-07-01" |
    python3 -c 'import json,sys;print(json.load(sys.stdin)["sku"]["name"])')
  curl -s -X PATCH -H "Authorization: Bearer $t" -H "Content-Type: application/json" \
    -d "{\"sku\":{\"name\":\"$sku\",\"tier\":\"Standard\",\"capacity\":0}}" \
    "https://management.azure.com${VMSS_ID}?api-version=2024-07-01" >/dev/null
}
# Whatever happens below (success, idle exit, crash), never leave a GPU running with nothing to do.
trap scale_in EXIT

if [[ "$IMAGE" == *"quickstart"* ]]; then
  echo "bootstrap image only, nothing to run"; exit 0
fi

export DEBIAN_FRONTEND=noninteractive
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
if ! command -v nvidia-ctk >/dev/null 2>&1; then
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey |
    gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list |
    sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
      >/etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update -y && apt-get install -y nvidia-container-toolkit
fi
nvidia-ctk runtime configure --runtime=docker && systemctl restart docker
command -v mount.cifs >/dev/null 2>&1 || apt-get install -y cifs-utils
nvidia-smi || { echo "no GPU visible"; exit 1; }

MGMT=$(token https://management.azure.com/)

# Models share (Azure Files). The key is read with the VM identity; it is never written to disk.
KEY=$(curl -s -X POST -H "Authorization: Bearer $MGMT" -H "Content-Length: 0" \
  "https://management.azure.com${MODELS_ID}/listKeys?api-version=2023-05-01" |
  python3 -c 'import json,sys;print(json.load(sys.stdin)["keys"][0]["value"])')
mkdir -p /models
mountpoint -q /models || mount -t cifs "//${MODELS_ACCOUNT}.file.core.windows.net/models" /models \
  -o "vers=3.1,username=${MODELS_ACCOUNT},password=${KEY},dir_mode=0777,file_mode=0777,serverino,nosharesock,actimeo=30,mfsymlinks"
unset KEY

# Container registry login with the VM identity.
REFRESH=$(curl -s -X POST "https://${ACR}/oauth2/exchange" \
  --data-urlencode "grant_type=access_token" --data-urlencode "service=${ACR}" --data-urlencode "access_token=${MGMT}" |
  python3 -c 'import json,sys;print(json.load(sys.stdin)["refresh_token"])')
echo "$REFRESH" | docker login "$ACR" -u 00000000-0000-0000-0000-000000000000 --password-stdin
docker pull "$IMAGE"

echo "== starting worker"
docker run --rm --gpus all --network host --shm-size 16g \
  -v /models:/models -v /mnt:/scratch \
  -e STORAGE_BACKEND=azure -e AZURE_STORAGE_ACCOUNT="$DATA_ACCOUNT" -e AZURE_CLIENT_ID="$CLIENT_ID" \
  -e WORKER_QUEUES=gpu-video,gpu-image -e EXIT_WHEN_IDLE_SECONDS="$IDLE_SECONDS" \
  -e MODELS_DIR=/models -e HF_HOME=/models/hf -e HF_HUB_OFFLINE=1 -e DATA_DIR=/scratch/studio -e TMPDIR=/scratch \
  "$IMAGE"
echo "== worker exited with $?"
