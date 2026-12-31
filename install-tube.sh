#!/bin/bash
# SwipeTube: il timer che ogni 5 minuti controlla se è l'ora scelta nelle Impostazioni e, se attivo, gira il film della notte.
set -e
cd "$(dirname "$(readlink -f "$0")")"; DIR=$PWD; U=~/.config/systemd/user; mkdir -p "$U"
cat > "$U/swipetube-night.service" <<EOF
[Unit]
Description=SwipeTube: il film della notte

[Service]
Type=oneshot
WorkingDirectory=$DIR
ExecStart=/usr/bin/systemd-inhibit --what=sleep:idle --who=SwipeTube --why="Film della notte" /usr/bin/python3 -u $DIR/server/tube.py night
EOF
cat > "$U/swipetube-night.timer" <<EOF
[Unit]
Description=SwipeTube: controllo dell'ora del film

[Timer]
OnCalendar=*:0/5
Persistent=false

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now swipetube-night.timer
echo "Fatto. Si attiva e si spegne da ⚙️ Impostazioni → SwipeTube."
