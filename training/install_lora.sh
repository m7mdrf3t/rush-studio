#!/usr/bin/env bash
# Copy a trained LoRA to the models share so it shows up in the RUSH Studio UI.
#
#   ./training/install_lora.sh <resource-group> <file.safetensors> <name> <base-model-key> <trigger> [label] [low-noise-file]
#
# base-model-key is a catalog key, e.g. wan22-i2v-a14b or zimage-turbo.
# For Wan 2.2 14B LoRAs, pass the low-noise expert file as the 7th argument; ai-toolkit saves
# the two experts separately when both are trained.
set -euo pipefail
RG="$1" FILE="$2" NAME="$3" BASE="$4" TRIGGER="$5" LABEL="${6:-$3}" LOW="${7:-}"

ACC="$(az deployment group show -g "$RG" -n rush-studio-bootstrap --query properties.outputs.modelsAccount.value -o tsv)"
KEY="$(az storage account keys list -g "$RG" -n "$ACC" --query '[0].value' -o tsv)"
TMP="$(mktemp -d)"
python3 - "$TMP/$NAME.json" "$BASE" "$TRIGGER" "$LABEL" "${LOW:+${NAME}_low.safetensors}" <<'EOF'
import json, sys
path, base, trigger, label, low = sys.argv[1:6]
meta = {"base": base, "trigger": trigger, "label": label, "default_scale": 0.8}
if low:
    meta["transformer_2_file"] = low
json.dump(meta, open(path, "w"), ensure_ascii=False, indent=2)
EOF
az storage directory create --account-name "$ACC" --account-key "$KEY" -s models -n loras -o none
az storage file upload --account-name "$ACC" --account-key "$KEY" -s models -p "loras/$NAME.safetensors" --source "$FILE" -o none
az storage file upload --account-name "$ACC" --account-key "$KEY" -s models -p "loras/$NAME.json" --source "$TMP/$NAME.json" -o none
if [[ -n "$LOW" ]]; then
  az storage file upload --account-name "$ACC" --account-key "$KEY" -s models -p "loras/${NAME}_low.safetensors" --source "$LOW" -o none
fi
rm -rf "$TMP"
echo "Installed LoRA '$NAME' for $BASE. Refresh the studio page to see it."
