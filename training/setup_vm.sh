#!/usr/bin/env bash
# Run once on the training VM (infra/training-vm.bicep) after `ssh azureuser@<ip>`.
# Mounts the data disk at /data and installs ostris/ai-toolkit, which trains LoRAs for
# Wan 2.2 (video) and Z-Image (images).
set -euo pipefail

if ! mountpoint -q /data; then
  DISK=/dev/disk/azure/scsi1/lun0
  if ! sudo blkid "$DISK" >/dev/null 2>&1; then sudo mkfs.ext4 -F "$DISK"; fi
  sudo mkdir -p /data && sudo mount "$DISK" /data && sudo chown "$USER" /data
  echo "$DISK /data ext4 defaults,nofail 0 2" | sudo tee -a /etc/fstab >/dev/null
fi

nvidia-smi
sudo apt-get update -y && sudo apt-get install -y ffmpeg git python3-venv

cd /data
[[ -d ai-toolkit ]] || git clone https://github.com/ostris/ai-toolkit.git
cd ai-toolkit
git submodule update --init --recursive
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt

export HF_HOME=/data/hf
echo 'export HF_HOME=/data/hf' >> ~/.bashrc
echo
echo "Ready. Copy your dataset to /data/datasets/<name>, then:"
echo "  cd /data/ai-toolkit && source venv/bin/activate"
echo "  python run.py /data/rush-studio/training/configs/<config>.yaml"
echo "Compare the config with config/examples/*wan22* and *zimage* in this ai-toolkit checkout; field names move between versions."
