#!/bin/bash
# Avvia il server di AI TikTok Studio (pannello PC + API per il telefono) su http://localhost:8787
cd "$(dirname "$(readlink -f "$0")")/server" || exit 1
export PATH="$HOME/.local/bin:$PATH"          # yt-dlp
exec "$(pwd -P)/../venv/bin/python" -m uvicorn main:app --host 0.0.0.0 --port 8787 --log-level warning
