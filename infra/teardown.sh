#!/usr/bin/env bash
# Deletes the whole resource group (apps, storage with all media and model weights, registry).
# Download anything you want to keep first.
set -euo pipefail
RG="${1:?usage: teardown.sh <resource-group>}"
read -r -p "Delete resource group '$RG' and everything in it? Type the name to confirm: " CONFIRM
[[ "$CONFIRM" == "$RG" ]] || { echo "Cancelled."; exit 1; }
az group delete -n "$RG" --yes --no-wait
echo "Deletion started."
