#!/bin/sh
# Installa SwipeReel per l'utente corrente e lo aggiunge al menu delle applicazioni.
set -e
src="$(cd "$(dirname "$0")" && pwd)"
dest="$HOME/.local/share/swipereel-client"
mkdir -p "$dest" "$HOME/.local/share/applications"
install -m 755 "$src/SwipeReel" "$dest/SwipeReel"
install -m 644 "$src/swipereel.png" "$dest/swipereel.png"
cat > "$HOME/.local/share/applications/swipereel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SwipeReel
Comment=Giudica i video di SwipeReel dal PC
Exec="$dest/SwipeReel"
Icon=$dest/swipereel.png
Terminal=false
Categories=AudioVideo;
EOF
echo "Installato: cerca «SwipeReel» nel menu. La prima volta, se il server è su un altro PC, avvialo dal terminale:"
echo "  $dest/SwipeReel"
