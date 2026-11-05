#!/usr/bin/env bash
set -euo pipefail
systemctl --user disable --now wayptt-tray.service wayptt-waybar.service wayptt.service || true
rm -f "$HOME/.config/systemd/user/wayptt-tray.service" "$HOME/.config/systemd/user/wayptt-waybar.service" "$HOME/.config/systemd/user/wayptt.service" "$HOME/.local/bin/wayptt"
rm -rf -- "$HOME/.local/share/wayptt/venv"
systemctl --user daemon-reload
printf '%s\n' 'Removed. Configuration is preserved in ~/.config/wayptt.' \
    'If stopped during PTT, microphones stay muted. Unmute with: pactl set-source-mute @DEFAULT_SOURCE@ 0'
