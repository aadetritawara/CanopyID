#!/bin/bash
# Runs once, as root, when the server first boots.
# Output: /var/log/cloud-init-output.log
set -euxo pipefail

# Spare memory for image builds.
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo "/swapfile none swap sw 0 0" >> /etc/fstab

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get -o DPkg::Lock::Timeout=300 install -y docker.io docker-compose-v2 docker-buildx
systemctl enable --now docker

snap install aws-cli --classic

mkdir -p /opt/canopyid
touch /opt/canopyid/.setup-complete
