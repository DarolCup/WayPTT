"""Opt-in test with real uinput and a fake audio server; never grabs physical devices."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from evdev import InputDevice, UInput
from evdev import ecodes as e

from wayptt.core import Config


@unittest.skipUnless(os.environ.get("WAYPTT_TEST_UINPUT") == "1", "opt-in uinput integration")
class LinuxIntegration(unittest.TestCase):
    def test_proxy_audio_ipc_restart_and_disconnect(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "config/wayptt").mkdir(parents=True)
            (root / "runtime").mkdir()
            (root / "bin").mkdir()
            audio = root / "audio.json"
            audio.write_text("false")
            pactl = root / "bin/pactl"
            pactl.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "p = Path(os.environ['FAKE_AUDIO'])\n"
                "if sys.argv[1] == '--format=json':\n"
                " print(json.dumps([{'name':'test-mic','mute':json.loads(p.read_text())}]))\n"
                "elif sys.argv[1] == 'set-source-mute':\n"
                " p.write_text(json.dumps(sys.argv[-1] == '1'))\n"
            )
            pactl.chmod(0o700)
            env = dict(
                os.environ,
                XDG_CONFIG_HOME=str(root / "config"),
                XDG_RUNTIME_DIR=str(root / "runtime"),
                FAKE_AUDIO=str(audio),
                PATH=str(root / "bin") + os.pathsep + os.environ["PATH"],
            )
            mouse = UInput(
                {
                    e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE],
                    e.EV_REL: [e.REL_X, e.REL_Y],
                },
                name="WayPTT integration fixture",
                bustype=e.BUS_VIRTUAL,
            )
            if mouse.device is None:
                mouse.close()
                self.skipTest("No access to the virtual event node; install 70-wayptt.rules")
            Config(devices=(mouse.device.path,)).save(root / "config/wayptt/config.toml")
            process = None

            def cli(command):
                result = subprocess.run(
                    [sys.executable, "-m", "wayptt.cli", command],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=True,
                )
                return json.loads(result.stdout)

            def until(condition):
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    try:
                        if condition():
                            return
                    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
                        pass
                    time.sleep(0.03)
                self.fail("Timed out waiting for daemon state")

            def start():
                return subprocess.Popen(
                    [sys.executable, "-m", "wayptt.cli", "daemon"],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            try:
                process = start()
                until(lambda: bool(cli("status")["devices"]))
                self.assertFalse(cli("status")["enabled"])
                cli("on")
                until(lambda: json.loads(audio.read_text()) is True)
                from evdev import list_devices

                proxy_path = None
                for path in list_devices():
                    dev = InputDevice(path)
                    if dev.name == "WayPTT: WayPTT integration fixture":
                        proxy_path = path
                    dev.close()
                self.assertIsNotNone(proxy_path)
                proxy = InputDevice(proxy_path)
                try:
                    mouse.write(e.EV_KEY, e.BTN_SIDE, 1)
                    mouse.syn()
                    until(lambda: json.loads(audio.read_text()) is False)
                    self.assertEqual(cli("status")["state"], "talking")
                    mouse.write(e.EV_KEY, e.BTN_SIDE, 0)
                    mouse.syn()
                    until(lambda: json.loads(audio.read_text()) is True)
                    self.assertEqual(cli("status")["state"], "muted")
                    # The button must remain private to PTT even in normal mic mode.
                    cli("off")
                    until(lambda: json.loads(audio.read_text()) is False)
                    mouse.write(e.EV_KEY, e.BTN_SIDE, 1)
                    mouse.syn()
                    mouse.write(e.EV_KEY, e.BTN_SIDE, 0)
                    mouse.syn()
                    time.sleep(0.1)
                    self.assertEqual(cli("status")["state"], "off")
                    self.assertFalse(json.loads(audio.read_text()))
                    forwarded = []
                    try:
                        forwarded = list(proxy.read())
                    except BlockingIOError:
                        pass
                    self.assertFalse(
                        any(ev.type == e.EV_KEY and ev.code == e.BTN_SIDE for ev in forwarded)
                    )
                finally:
                    proxy.close()
                cli("on")
                until(lambda: json.loads(audio.read_text()) is True)
                process.terminate()
                process.wait(timeout=10)
                self.assertEqual(process.returncode, 0)
                process = start()
                until(lambda: cli("status")["enabled"] and bool(cli("status")["devices"]))
                mouse.write(e.EV_KEY, e.BTN_SIDE, 1)
                mouse.syn()
                until(lambda: json.loads(audio.read_text()) is False)
                mouse.close()
                mouse = None
                until(lambda: json.loads(audio.read_text()) is True)
                self.assertEqual(cli("status")["state"], "muted")
                cli("off")
                until(lambda: json.loads(audio.read_text()) is False)
            finally:
                if process and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
                if mouse:
                    mouse.close()

