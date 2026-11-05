import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import time

from .core import Config, runtime_path


def request(command, **kwargs):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10)
        client.connect(str(runtime_path() / "control.sock"))
        client.sendall((json.dumps({"command": command, **kwargs}) + "\n").encode())
        response = b""
        while not response.endswith(b"\n"):
            block = client.recv(4096)
            if not block:
                raise RuntimeError("Daemon closed the connection")
            response += block
            if len(response) > 65536:
                raise RuntimeError("IPC response too large")
    result = json.loads(response)
    if result.get("failed"):
        raise RuntimeError(result["error"])
    return result


def waybar_status():
    try:
        state = request("status")
    except (OSError, RuntimeError) as exc:
        state = {"state": "offline", "error": str(exc)}
    error = state.get("error")
    kind = "error" if error else state["state"]
    labels = {
        "off": "PTT OFF",
        "talking": "PTT LIVE",
        "muted": "PTT MUTED",
        "offline": "PTT OFFLINE",
        "error": "PTT ERROR",
    }
    tooltip = error or (
        f"Режим: {state['state']}\nПереключение: {state.get('toggle')}\n"
        f"Говорить: {state.get('talk')}\nЛКМ: переключить · ПКМ: настройки"
    )
    return {"text": labels[kind], "class": kind, "tooltip": tooltip}


def choose(prompt, choices=(), *, editable=False):
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    kdialog = shutil.which("kdialog")
    if kdialog and ("KDE" in desktop or not (shutil.which("wofi") or shutil.which("rofi"))):
        choices = list(dict.fromkeys(choices))
        custom = "Другое… (ввести evdev-код)"
        args = ["kdialog", "--title", "WayPTT"]
        if not choices:
            args += ["--inputbox", prompt, ""]
        else:
            args += ["--default", choices[0], "--combobox", prompt, *choices]
            if editable:
                args.append(custom)
        result = subprocess.run(args, text=True, capture_output=True)
        value = result.stdout.strip() if result.returncode == 0 else ""
        if editable and value == custom:
            result = subprocess.run(
                ["kdialog", "--title", "WayPTT", "--inputbox", prompt, choices[0]],
                text=True,
                capture_output=True,
            )
            value = result.stdout.strip() if result.returncode == 0 else ""
        return value
    if shutil.which("wofi"):
        args = ["wofi", "--dmenu", "--prompt", prompt]
    elif shutil.which("rofi"):
        args = ["rofi", "-dmenu", "-p", prompt]
    else:
        raise RuntimeError("Install kdialog (KDE Plasma), wofi or rofi for the settings menu")
    result = subprocess.run(args, input="\n".join(choices), text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def menu():
    state = request("status")
    action = choose(
        "WayPTT",
        [
            "1 · Выключить PTT" if state["enabled"] else "1 · Включить PTT",
            "2 · Изменить сочетание переключения",
            "3 · Изменить кнопку разговора",
            "4 · Перезагрузить конфиг",
        ],
    )
    if action.startswith("1"):
        request("off" if state["enabled"] else "on")
    elif action.startswith("2"):
        edit_binding("toggle")
    elif action.startswith("3"):
        edit_binding("talk")
    elif action.startswith("4"):
        request("reload")


def edit_binding(setting):
    state = request("status")
    if setting == "toggle":
        choices = [state["toggle"], "KEY_LEFTMETA+KEY_U", "KEY_LEFTCTRL+KEY_LEFTALT+KEY_P"]
        prompt = "Сочетание переключения (evdev, через +)"
    else:
        choices = list(
            dict.fromkeys([state["talk"], "BTN_SIDE", "BTN_EXTRA", "BTN_MIDDLE", "KEY_F9"])
        )
        prompt = "Кнопка разговора (evdev)"
    while True:
        value = choose(prompt, choices, editable=True)
        if not value:
            return
        try:
            request("configure", changes={setting: value})
            return
        except (ValueError, RuntimeError) as exc:
            prompt = str(exc)


def devices():
    from evdev import InputDevice, list_devices
    from evdev import ecodes as e

    from .daemon import PREFIX

    for path in sorted(list_devices()):
        try:
            device = InputDevice(path)
            try:
                if device.name.startswith(PREFIX):
                    continue
                keys = device.capabilities().get(e.EV_KEY, [])
                names = [e.BTN.get(code, e.KEY.get(code, str(code))) for code in keys]
                print(
                    json.dumps(
                        {"path": path, "name": device.name, "keys": names}, ensure_ascii=False
                    )
                )
            finally:
                device.close()
        except OSError as exc:
            print(f"{path}: {exc}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="System-wide Push-To-Talk for Linux/Wayland")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in (
        "daemon",
        "toggle",
        "on",
        "off",
        "status",
        "reload",
        "menu",
        "devices",
        "check-config",
        "safe-stop",
        "tray",
        "edit-toggle",
        "edit-talk",
    ):
        sub.add_parser(command)
    waybar = sub.add_parser("waybar")
    waybar.add_argument("--watch", action="store_true")
    configure = sub.add_parser("set")
    configure.add_argument("setting", choices=["toggle", "talk"])
    configure.add_argument("value")
    args = parser.parse_args()
    try:
        if args.command == "daemon":
            import asyncio

            from .daemon import Daemon

            logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
            asyncio.run(Daemon().run())
        elif args.command == "tray":
            import asyncio

            from .tray import Tray

            logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
            asyncio.run(Tray().run())
        elif args.command in ("edit-toggle", "edit-talk"):
            edit_binding(args.command.removeprefix("edit-"))
        elif args.command == "safe-stop":
            import asyncio

            from .audio import Audio

            path = runtime_path() / "mode.json"
            if path.exists():
                try:
                    enabled = json.loads(path.read_text()).get("enabled", True)
                except (OSError, ValueError):
                    enabled = True
                if enabled:
                    try:
                        scope = Config.load().audio_scope
                    except (OSError, ValueError):
                        scope = "all"
                    asyncio.run(Audio(scope).apply(True))
        elif args.command == "check-config":
            print(Config.load())
        elif args.command == "devices":
            devices()
        elif args.command == "menu":
            menu()
        elif args.command == "waybar":
            while True:
                print(json.dumps(waybar_status(), ensure_ascii=False), flush=True)
                if not args.watch:
                    break
                time.sleep(0.5)
        elif args.command == "set":
            print(
                json.dumps(
                    request("configure", changes={args.setting: args.value}), ensure_ascii=False
                )
            )
        else:
            print(json.dumps(request(args.command), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"wayptt: {exc}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, BrokenPipeError):
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

