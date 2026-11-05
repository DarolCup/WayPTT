#!/usr/bin/env bash
# Run as the desktop user: bash scripts/install-fedora.sh
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if (( EUID == 0 )); then
    echo 'Run this script as your desktop user, without sudo.' >&2
    exit 1
fi
if [[ -e /run/ostree-booted ]]; then
    echo 'This installer supports Fedora KDE with dnf. See docs/fedora.md for Kinoite.' >&2
    exit 1
fi
if ! command -v dnf >/dev/null; then
    echo 'dnf is required. For other distributions use scripts/install.sh.' >&2
    exit 1
fi
sudo dnf install -y python3 python3-pip python3-devel gcc kernel-headers \
    pulseaudio-utils pipewire-pulseaudio kdialog

# Build/install before changing device permissions or starting services.
bash "$project_dir/scripts/install.sh"
sudo modprobe uinput
sudo install -m 644 "$project_dir/integrations/70-wayptt.rules" \
    /etc/udev/rules.d/70-wayptt.rules
printf '%s\n' uinput | sudo tee /etc/modules-load.d/wayptt.conf >/dev/null
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=input
sudo udevadm trigger --subsystem-match=misc
sudo udevadm settle

# Plasma normally imports these at login; also support the current session.
session_vars=()
for name in WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE; do
    if [[ -n "${!name:-}" ]]; then session_vars+=("$name"); fi
done
if (( ${#session_vars[@]} )); then
    systemctl --user import-environment "${session_vars[@]}"
fi
systemctl --user enable wayptt.service wayptt-tray.service
systemctl --user restart wayptt.service wayptt-tray.service
printf '%s\n' 'WayPTT is running. Look for the radio icon in the Plasma system tray.' \
    'Toggle PTT: left Super+U. Hold the lower mouse side button to talk.' \
    'Status: ~/.local/bin/wayptt status' \
    'Setup and troubleshooting: docs/fedora.md'
