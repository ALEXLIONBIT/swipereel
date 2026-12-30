#!/bin/bash
# Accessi e pubblicazione sui social (browser virtuale) su http://localhost:8789/accessi
cd "$(dirname "$(readlink -f "$0")")/server" || exit 1
umask 077
exec "$(pwd -P)/../venv/bin/python" -m uvicorn social:app --host 0.0.0.0 --port 8789 --log-level warning
