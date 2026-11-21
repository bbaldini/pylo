#!/bin/sh
# Installa Pylo per l'utente corrente (nessun permesso di amministratore).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons"
cp "$DIR/Pylo" "$HOME/.local/bin/pylo"
chmod +x "$HOME/.local/bin/pylo"
cp "$DIR/pylo.png" "$HOME/.local/share/icons/pylo.png"
cat > "$HOME/.local/share/applications/pylo.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Pylo
Comment=Turni della Medicina D
Exec=$HOME/.local/bin/pylo
Icon=$HOME/.local/share/icons/pylo.png
Terminal=false
Categories=Office;
DESK
echo "Pylo installato: lo trovi nel menu delle applicazioni (oppure scrivi 'pylo' nel terminale)."
