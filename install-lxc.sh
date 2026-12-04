#!/usr/bin/env bash
# Installerar Underhåll i en Debian/Ubuntu-LXC på Proxmox (utan Docker).
# Kör som root inne i containern, från mappen där filerna packats upp.
set -euo pipefail
apt-get update && apt-get install -y python3 python3-venv tzdata
timedatectl set-timezone Europe/Stockholm 2>/dev/null || ln -sf /usr/share/zoneinfo/Europe/Stockholm /etc/localtime
id underhall >/dev/null 2>&1 || useradd --system --home /opt/underhall underhall
mkdir -p /opt/underhall
cp -r app requirements.txt underhall.service /opt/underhall/
[ -f .env ] && cp .env /opt/underhall/.env
[ -f /opt/underhall/.env ] || printf "TZ=Europe/Stockholm\n" > /opt/underhall/.env
python3 -m venv /opt/underhall/venv
/opt/underhall/venv/bin/pip install -r /opt/underhall/requirements.txt
mkdir -p /opt/underhall/data && chown -R underhall:underhall /opt/underhall
cp /opt/underhall/underhall.service /etc/systemd/system/underhall.service
systemctl daemon-reload && systemctl enable --now underhall
echo "Klart! Öppna http://$(hostname -I | awk '{print $1}'):8090"
