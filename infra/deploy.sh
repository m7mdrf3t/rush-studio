#!/usr/bin/env bash
# Deploys RUSH Studio to Azure. This CREATES BILLABLE RESOURCES in your subscription.
#
# Needs: Azure CLI logged in (az login), Owner (or Contributor + User Access Administrator) on the
# subscription or the new resource group, because the template creates role assignments.
# Docker is NOT needed: images build inside Azure Container Registry.
#
#   ./infra/deploy.sh --subscription <id> --yes
#
# Defaults: resource group rush-studio, East US (cheapest A100 spot), spot GPU mode,
# and only the three models needed to start (Wan 2.2 I2V 14B, Z-Image Turbo, Qwen-Image-Edit).
#
# Steps:
#   0. checks spot GPU quota in the region
#   1. resource group + infrastructure with placeholder images
#   2. build api + worker images in ACR (the worker image is large; first build ~30-60 min)
#   3. redeploy with the real images
#   4. start the model-sync job (downloads the weights to the models share; ~1-2 h for the default set)
set -euo pipefail

SUB="" RG="rush-studio" LOC="eastus" PREFIX="rushstudio" YES=0 SKIP_SYNC=0 GPU_MODE="spot"
MODELS="wan22-i2v-a14b zimage-turbo qwen-image-edit-2511"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --subscription) SUB="$2"; shift 2 ;;
    --resource-group) RG="$2"; shift 2 ;;
    --location) LOC="$2"; shift 2 ;;
    --prefix) PREFIX="$2"; shift 2 ;;
    --gpu-mode) GPU_MODE="$2"; shift 2 ;;   # spot (default) or serverless
    --models) MODELS="$2"; shift 2 ;;       # "all" for every model in the catalog
    --skip-model-sync) SKIP_SYNC=1; shift ;;
    --yes) YES=1; shift ;;
    *) echo "unknown arg $1"; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ -n "$SUB" ]] && az account set --subscription "$SUB"
echo "Subscription: $(az account show --query '{name:name,id:id}' -o tsv)"
echo "Resource group: $RG   Region: $LOC   GPU mode: $GPU_MODE   Prefix: $PREFIX"

if [[ $YES -ne 1 ]]; then
  echo "This creates billable Azure resources. Re-run with --yes to continue."
  exit 1
fi

for p in Microsoft.App Microsoft.ContainerRegistry Microsoft.OperationalInsights Microsoft.Storage Microsoft.Compute Microsoft.Network Microsoft.ManagedIdentity Microsoft.DevTestLab; do
  az provider register -n "$p" -o none || true
done

if [[ "$GPU_MODE" == "spot" ]]; then
  SPOT="$(az vm list-usage -l "$LOC" --query "[?name.value=='lowPriorityCores'] | [0].[currentValue,limit]" -o tsv 2>/dev/null || true)"
  LIMIT="$(echo "$SPOT" | awk '{print $2}')"
  echo "Spot vCPU quota in $LOC: ${SPOT:-unknown} (needs 24 free for one A100)"
  if [[ -n "$LIMIT" && "$LIMIT" -lt 24 ]]; then
    echo "!! Spot quota is below 24. The platform will deploy, but the GPU machine can't start until"
    echo "   you raise 'Total Regional Spot vCPUs' in $LOC to 24 or more (Portal > Quotas > Compute)."
  fi
fi

if [[ -z "${STUDIO_API_KEY:-}" ]]; then
  STUDIO_API_KEY="$(openssl rand -hex 24)"
  echo
  echo "Generated your login key. SAVE IT NOW, you need it to open RUSH Studio:"
  echo "  $STUDIO_API_KEY"
  echo
fi

az group create -n "$RG" -l "$LOC" --tags app=rush-studio -o none

deploy() {
  az deployment group create -g "$RG" -n "rush-studio-$1" -f "$ROOT/infra/main.bicep" \
    -p location="$LOC" prefix="$PREFIX" gpuMode="$GPU_MODE" studioApiKey="$STUDIO_API_KEY" hfToken="${HF_TOKEN:-}" imageTag="$1" \
    --query properties.outputs -o json
}
out() { python3 -c "import json,sys;print(json.load(sys.stdin)['$1']['value'])"; }

echo "==> 1/4 infrastructure"
OUT="$(deploy bootstrap)"
ACR="$(echo "$OUT" | out acrName)"
JOB="$(echo "$OUT" | out modelSyncJob)"

TAG="$(date -u +%Y%m%d%H%M)"
echo "==> 2/4 building images in $ACR (tag $TAG)"
az acr build -r "$ACR" -t "rush-studio-api:$TAG" -f "$ROOT/api/Dockerfile" "$ROOT" -o none
az acr build -r "$ACR" -t "rush-studio-worker:$TAG" -f "$ROOT/worker/Dockerfile" "$ROOT" --timeout 7200 -o none

echo "==> 3/4 deploying images"
OUT="$(deploy "$TAG")"
URL="$(echo "$OUT" | out apiUrl)"

if [[ $SKIP_SYNC -eq 0 ]]; then
  echo "==> 4/4 starting model download job"
  if [[ "$MODELS" == "all" ]]; then
    az containerapp job start -g "$RG" -n "$JOB" -o none
  else
    az containerapp job start -g "$RG" -n "$JOB" --image "$ACR.azurecr.io/rush-studio-worker:$TAG" \
      --command python --args /srv/scripts/sync_models.py $MODELS -o none
  fi
  echo "Follow it with: az containerapp job execution list -g $RG -n $JOB -o table"
fi

echo "==> health check"
for i in $(seq 1 30); do
  if curl -fsS "$URL/api/health" >/dev/null 2>&1; then echo "API is up"; break; fi
  sleep 10
done

echo
echo "Done. Open $URL on your phone or laptop and paste the login key."
echo "Images and videos work once the model download job finishes."
