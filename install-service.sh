#!/bin/bash
# Installa AI TikTok Studio come servizio utente: parte da solo al login e gira in background.
# Il lavoro di generazione resta spento finche' non accendi l'interruttore nel pannello o nell'app.
set -e
DIR="$(dirname "$(readlink -f "$0")")"
chmod +x "$DIR/run.sh"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/ai-tiktok-studio.service" <<EOF
[Unit]
Description=AI TikTok Studio (server PC)
After=network-online.target

[Service]
EnvironmentFile=-%h/.config/swipereel.env
ExecStart=$DIR/run.sh
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
if ss -ltn 2>/dev/null | grep -q ':8787 '; then
  # un server e' gia' acceso (avviato a mano): non lo interrompo, il servizio partira' dal prossimo login
  systemctl --user enable ai-tiktok-studio.service
  echo "Servizio registrato: partira' da solo al prossimo login (il server attuale resta acceso)."
else
  systemctl --user enable --now ai-tiktok-studio.service
  echo "Servizio attivo. Pannello: http://localhost:8787"
fi
echo "Log: journalctl --user -u ai-tiktok-studio -f"
