"""Configuration and input state. No I/O in the event filter."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from evdev import ecodes as e


def config_path():
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wayptt/config.toml"


def runtime_path():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise RuntimeError("XDG_RUNTIME_DIR is unset; run inside a user session")
    path = Path(base) / "wayptt"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def keycode(name):
    if not isinstance(name, str) or not name.startswith(("KEY_", "BTN_")):
        raise ValueError("Use an evdev KEY_* or BTN_* name")
    value = e.ecodes.get(name)
    if value is None or value not in e.bytype[e.EV_KEY]:
        raise ValueError(f"Unknown input key: {name}")
    return value


@dataclass(frozen=True)
class Config:
    toggle: str = "KEY_LEFTMETA+KEY_U"
    talk: str = "BTN_SIDE"
    devices: tuple[str, ...] = ()
    audio_scope: str = "all"
    reserve_talk: bool = True

    def __post_init__(self):
        if not isinstance(self.toggle, str):
            raise ValueError("toggle must be a string")
        parts = self.toggle.split("+")
        if len(parts) < 2 or len(set(parts)) != len(parts):
            raise ValueError("toggle needs a modifier and a key, e.g. KEY_LEFTMETA+KEY_U")
        modifiers = {
            "KEY_LEFTMETA",
            "KEY_RIGHTMETA",
            "KEY_LEFTCTRL",
            "KEY_RIGHTCTRL",
            "KEY_LEFTALT",
            "KEY_RIGHTALT",
            "KEY_LEFTSHIFT",
            "KEY_RIGHTSHIFT",
        }
        if not all(p in modifiers for p in parts[:-1]):
            raise ValueError("All toggle keys except the last must be modifiers")
        for part in parts:
            keycode(part)
        if keycode(self.talk) in self.toggle_codes:
            raise ValueError("talk must differ from toggle keys")
        if type(self.reserve_talk) is not bool:
            raise ValueError("reserve_talk must be true or false")
        if self.audio_scope not in ("all", "default"):
            raise ValueError("audio_scope must be 'all' or 'default'")
        if not isinstance(self.devices, (tuple, list)) or not all(
            isinstance(x, str) for x in self.devices
        ):
            raise ValueError("devices must be a list of input paths")

    @property
    def toggle_codes(self):
        return tuple(keycode(p) for p in self.toggle.split("+"))

    @property
    def talk_code(self):
        return keycode(self.talk)

    @classmethod
    def load(cls, path=None):
        path = path or config_path()
        if not path.exists():
            return cls()
        data = tomllib.loads(path.read_text())
        unknown = data.keys() - {"toggle", "talk", "devices", "audio_scope", "reserve_talk"}
        if unknown:
            raise ValueError(f"Unknown configuration keys: {', '.join(sorted(unknown))}")
        return cls(**data)

    def save(self, path=None):
        import json

        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # JSON strings and arrays used here are valid TOML basic strings and arrays.
        text = (
            "\n".join(
                f"{k} = {json.dumps(v)}"
                for k, v in (
                    ("toggle", self.toggle),
                    ("talk", self.talk),
                    ("devices", list(self.devices)),
                    ("audio_scope", self.audio_scope),
                    ("reserve_talk", self.reserve_talk),
                )
            )
            + "\n"
        )
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.replace(path)


@dataclass
class Gate:
    config: Config
    enabled: bool = False
    pressed: dict[str, set[int]] = field(default_factory=dict)
    suppressed: set[tuple[str, int]] = field(default_factory=set)
    speaking: set[str] = field(default_factory=set)
    armed: bool = True

    @property
    def muted(self):
        return self.enabled and not self.speaking

    def mode(self, enabled):
        if self.enabled != enabled:
            self.enabled = enabled
            self.speaking.clear()
            # Enabling while the button is held requires a fresh press.
            self.armed = not any(self.config.talk_code in p for p in self.pressed.values())

    def forget(self, device):
        self.pressed.pop(device, None)
        self.speaking.discard(device)
        self.suppressed = {p for p in self.suppressed if p[0] != device}
        if not any(self.config.talk_code in p for p in self.pressed.values()):
            self.armed = True

    def event(self, device, code, value):
        """Return True to consume the event. Keyboard toggle is observed only."""
        was_down = any(code in keys for keys in self.pressed.values())
        keys = self.pressed.setdefault(device, set())
        token = (device, code)
        if value == 1:
            keys.add(code)
        elif value == 0:
            keys.discard(code)
        all_keys = set().union(*self.pressed.values())
        if code == self.config.toggle_codes[-1] and value == 1 and not was_down:
            if set(self.config.toggle_codes).issubset(all_keys):
                self.mode(not self.enabled)
        if code != self.config.talk_code:
            return False
        # Match each consumed press with a consumed release, even across mode changes.
        consume = self.config.reserve_talk or token in self.suppressed
        if value == 1 and (self.enabled or self.config.reserve_talk):
            self.suppressed.add(token)
            consume = True
            if self.enabled and self.armed:
                self.speaking.add(device)
        if value == 0:
            self.speaking.discard(device)
            self.suppressed.discard(token)
            if not any(code in p for p in self.pressed.values()):
                self.armed = True
        return consume
