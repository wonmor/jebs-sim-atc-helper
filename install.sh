#!/bin/bash
# Set up the Python environment and add an app menu entry.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ -x venv/bin/python ] || python3 -m venv --system-site-packages venv
venv/bin/python -m pip install -q -r requirements.txt
command -v claude >/dev/null || echo "Note: Claude Code was not found. Install it and sign in first."
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/jebs-sim-atc-helper.desktop" <<D
[Desktop Entry]
Type=Application
Name=Jeb's Sim ATC Helper
Comment=Phraseology suggestions for simulated air traffic control
Exec="$PWD/venv/bin/python" "$PWD/sim_atc_helper.py"
Icon=audio-headset
Categories=Game;Simulation;
D
echo "Done. Open Jeb's Sim ATC Helper from your app menu."
