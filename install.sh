#!/bin/bash
# SwipeReel - installazione.
#   ./install.sh             controlla i requisiti, crea l'ambiente Python e le cartelle
#   ./install.sh --apk       in piu' compila l'app Android (serve Android SDK + JDK 17/21)
#   ./install.sh --service   in piu' installa il servizio utente (parte da solo al login)
set -e
DIR="$(dirname "$(readlink -f "$0")")"
cd "$DIR"
APK=0; SERVICE=0
for a in "$@"; do [ "$a" = "--apk" ] && APK=1; [ "$a" = "--service" ] && SERVICE=1; done

ok()   { echo "  [ok]   $*"; }
warn() { echo "  [!!]   $*"; }
need() { command -v "$1" >/dev/null 2>&1 && ok "$1" || { warn "$1 manca: $2"; MISSING=1; }; }

echo "== Controllo requisiti"
MISSING=0
need python3 "installa Python 3.10+"
need ffmpeg  "installa ffmpeg (serve anche ffprobe)"
need ollama  "installa Ollama e scarica un modello (es. un Qwen da 30B+)"
command -v yt-dlp >/dev/null 2>&1 && ok yt-dlp || warn "yt-dlp manca (facoltativo: serve solo per leggere i link TikTok nelle proposte)"
LTX="${LTX_TOOLS:-$HOME/ltx-tools}"
[ -f "$LTX/long_video.py" ] && ok "LTX tools: $LTX" || { warn "non trovo $LTX/long_video.py: serve la tua installazione di ComfyUI + LTX con gli script di generazione (vedi README, variabile LTX_TOOLS)"; MISSING=1; }
COMFY="${COMFY_PY:-$HOME/comfyui-venv/bin/python}"
[ -x "$COMFY" ] && ok "ComfyUI python: $COMFY" || { warn "non trovo $COMFY (variabile COMFY_PY)"; MISSING=1; }
command -v nvidia-smi >/dev/null 2>&1 && ok "GPU: $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | head -1)" || warn "nvidia-smi non trovato: LTX richiede una GPU NVIDIA"
[ "$MISSING" = 1 ] && echo "   -> Puoi continuare: l'installazione crea comunque il server, ma non genera video finche' non risolvi i punti [!!]."

echo "== Ambiente Python"
[ -d venv ] || python3 -m venv venv
./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt
ok "dipendenze installate"
chmod +x run.sh install-service.sh
mkdir -p data

if [ "$APK" = 1 ]; then
  echo "== App Android"
  SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
  [ -d "$SDK" ] || { echo "Android SDK non trovato in $SDK (imposta ANDROID_HOME)"; exit 1; }
  for J in /usr/lib/jvm/java-21-openjdk /usr/lib/jvm/java-17-openjdk /usr/lib/jvm/java-21-openjdk-amd64 /usr/lib/jvm/java-17-openjdk-amd64; do
    [ -d "$J" ] && { export JAVA_HOME="$J"; break; }
  done
  echo "sdk.dir=$SDK" > android/local.properties
  (cd android && chmod +x gradlew && ./gradlew assembleDebug --console=plain -q)
  cp android/app/build/outputs/apk/debug/app-debug.apk SwipeReel.apk
  ok "APK pronto: $DIR/SwipeReel.apk (copialo sul telefono e installalo)"
fi

if [ "$SERVICE" = 1 ]; then
  echo "== Servizio in background"
  ./install-service.sh
fi

echo
echo "Fatto. Avvia con:  ./run.sh     (oppure ./install.sh --service per l'avvio automatico)"
echo "Poi apri http://localhost:8787, carica la tua foto e collega il telefono."
