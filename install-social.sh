#!/bin/bash
# Installa il servizio che pubblica sui social (server/social.py). Servono Google Chrome e Xvfb.
set -e
DIR="$(dirname "$(readlink -f "$0")")"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/swipereel-social.service" <<EOF
[Unit]
Description=SwipeReel: accessi e pubblicazione sui social
After=network-online.target

[Service]
ExecStart=$DIR/run-social.sh
Restart=on-failure
RestartSec=5
TimeoutStopSec=25
KillMode=mixed

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now swipereel-social.service
echo "Attivo: http://localhost:8789/accessi   Log: journalctl --user -u swipereel-social -f"
