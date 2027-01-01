#!/usr/bin/env bash
# Install the session-user launcher used by the plugin on NixOS.
# Run as the desktop user whose Steam session runs Decky (not as root).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

install -Dm755 "$here/deckyam-launchd.py" "$HOME/.local/bin/deckyam-launchd.py"
install -Dm644 "$here/deckyam-launch.socket" "$HOME/.config/systemd/user/deckyam-launch.socket"
install -Dm644 "$here/deckyam-launch@.service" "$HOME/.config/systemd/user/deckyam-launch@.service"

systemctl --user daemon-reload
systemctl --user enable --now deckyam-launch.socket

echo
systemctl --user --no-pager status deckyam-launch.socket || true
echo
echo "Installed. The plugin now starts the player through this socket."
echo "If the player payload was just (re)downloaded, also run:"
echo "  sudo $here/patch-player.sh"
