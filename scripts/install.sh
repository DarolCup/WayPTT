#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
app_dir="$HOME/.local/share/wayptt"
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/wayptt"
for tool in python3 pactl; do
    command -v "$tool" >/dev/null || { echo "Missing dependency: $tool" >&2; exit 1; }
done
mkdir -p "$app_dir" "$HOME/.local/bin" "$config_dir" "$HOME/.config/systemd/user"
if command -v uv >/dev/null; then
    uv venv --allow-existing "$app_dir/venv"
    uv pip install --python "$app_dir/venv/bin/python" "$project_dir"
else
    python3 -m venv "$app_dir/venv"
    "$app_dir/venv/bin/python" -m pip install "$project_dir"
fi
ln -sfn "$app_dir/venv/bin/wayptt" "$HOME/.local/bin/wayptt"
if [[ ! -f "$config_dir/config.toml" ]]; then
    install -m 600 "$project_dir/config/config.toml" "$config_dir/config.toml"
fi
install -m 644 "$project_dir/integrations/wayptt.service" "$HOME/.config/systemd/user/wayptt.service"
install -m 644 "$project_dir/integrations/wayptt-waybar.service" "$HOME/.config/systemd/user/wayptt-waybar.service"
install -m 644 "$project_dir/integrations/waybar-panel.jsonc" "$app_dir/waybar-panel.jsonc"
install -m 644 "$project_dir/integrations/waybar.css" "$app_dir/waybar.css"
install -m 644 "$project_dir/integrations/wayptt-tray.service" "$HOME/.config/systemd/user/wayptt-tray.service"
systemctl --user daemon-reload
printf '%s\n' 'Installed. Run: systemctl --user enable --now wayptt.service wayptt-tray.service' \
    'Check input access and read README.md before starting.'
