import asyncio
import contextlib
import fcntl
import json
import logging
import os
import signal
from pathlib import Path

from evdev import InputDevice, UInput, list_devices
from evdev import ecodes as e

from .audio import Audio
from .core import Config, Gate, config_path, runtime_path

LOG = logging.getLogger(__name__)
PREFIX = "WayPTT: "


class Daemon:
    def __init__(self):
        self.config = Config.load()
        self.gate = Gate(self.config)
        self.audio = Audio(self.config.audio_scope)
        self.devices = {}
        self.stopping = asyncio.Event()
        self.changed = asyncio.Event()
        self.error = ""
        self.input_error = ""
        self.config_error = ""
        self.applied = None
        self.server = None
        self.clients = set()
        self.management = asyncio.Lock()

    def save_mode(self):
        path = runtime_path() / "mode.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"enabled": self.gate.enabled}))
        tmp.replace(path)

    def status(self):
        state = "off" if not self.gate.enabled else "talking" if self.gate.speaking else "muted"
        error = self.config_error or self.input_error or self.error
        return {
            "enabled": self.gate.enabled,
            "state": state,
            "muted": self.applied,
            "error": error,
            "toggle": self.config.toggle,
            "talk": self.config.talk,
            "devices": [v[0].name for v in self.devices.values()],
        }

    async def audio_loop(self):
        while not self.stopping.is_set():
            self.changed.clear()
            try:
                desired = self.gate.muted
                # Keep enforcing PTT while active, including after audio server restarts.
                if self.gate.enabled or self.applied != desired or self.error:
                    await self.audio.apply(desired)
                    self.applied = desired
                    self.error = ""
            except Exception as exc:
                self.error = str(exc)
                self.applied = None
                LOG.warning("Audio: %s", exc)
            try:
                await asyncio.wait_for(self.changed.wait(), 0.5)
            except TimeoutError:
                pass

    async def read_device(self, dev, ui):
        dropping = False
        try:
            async for event in dev.async_read_loop():
                # Ignore the incomplete frame and resync after a kernel buffer overrun.
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    self.gate.forget(dev.path)
                    if ui:
                        for code in ui.device.active_keys():
                            ui.write(e.EV_KEY, code, 0)
                        ui.syn()
                    dropping = True
                    self.changed.set()
                    continue
                if dropping:
                    if event.type == e.EV_SYN and event.code == e.SYN_REPORT:
                        dropping = False
                    continue
                before = (self.gate.enabled, self.gate.muted)
                consume = False
                if event.type == e.EV_KEY:
                    consume = self.gate.event(dev.path, event.code, event.value)
                if ui and not consume:
                    # Scan codes could otherwise leak information about consumed keys.
                    if event.type != e.EV_MSC or event.code != e.MSC_SCAN:
                        ui.write_event(event)
                if before != (self.gate.enabled, self.gate.muted):
                    if before[0] != self.gate.enabled:
                        self.save_mode()
                    self.changed.set()
        except asyncio.CancelledError:
            raise
        except OSError as exc:
            LOG.warning("Input disconnected: %s: %s", dev.path, exc)
        finally:
            self.gate.forget(dev.path)
            self.changed.set()
            if ui:
                with contextlib.suppress(OSError):
                    dev.ungrab()
                ui.close()
            dev.close()

    async def scan(self):
        async with self.management:
            await self._scan()

    def probe_device(self, path):
        with contextlib.closing(InputDevice(path)) as dev:
            if dev.name.startswith(PREFIX) or (
                dev.info.bustype == e.BUS_VIRTUAL and not self.config.devices
            ):
                return None
            keys = set(dev.capabilities().get(e.EV_KEY, []))
            proxy = self.config.talk_code in keys
            observe = self.config.toggle_codes[-1] in keys
            # Modifier-only devices participate in chords across keyboards.
            observe = observe or bool(keys.intersection(self.config.toggle_codes[:-1]))
            return proxy if proxy or observe else None

    async def _scan(self):
        candidates = self.config.devices or list_devices()
        errors = []
        for raw_path in candidates:
            path = os.path.realpath(raw_path)
            if path in self.devices:
                continue
            dev = None
            ui = None
            try:
                # Opening/probing/closing unrelated input devices can block in the
                # kernel. Keep hotplug discovery off the mouse-forwarding loop.
                proxy = await asyncio.to_thread(self.probe_device, path)
                if proxy is None:
                    continue
                dev = InputDevice(path)
                if proxy:
                    # Do not take over a device while a user is holding a button/key.
                    if dev.active_keys():
                        dev.close()
                        continue
                    ui = UInput.from_device(
                        dev, name=PREFIX + dev.name[:65], phys="wayptt/" + Path(path).name
                    )
                    # Give libinput time to discover the replacement before grabbing.
                    await asyncio.sleep(0.15)
                    if dev.active_keys():
                        ui.close()
                        dev.close()
                        continue
                    dev.grab()
                task = asyncio.create_task(self.read_device(dev, ui))
                self.devices[path] = (dev, task, proxy)
                LOG.info("%s %s (%s)", "Proxy" if proxy else "Observe", dev.name, path)
            except (OSError, ValueError) as exc:
                if ui:
                    ui.close()
                if dev:
                    dev.close()
                errors.append(f"{path}: {exc}")
        proxies = any(item[2] for item in self.devices.values())
        self.input_error = (
            ""
            if proxies
            else "Talk device unavailable. Check input/uinput permissions and devices config."
        )
        if not proxies:
            self.gate.speaking.clear()
            self.changed.set()
        if errors and not proxies:
            LOG.debug("Input: %s", "; ".join(errors))

    async def monitor(self):
        stamp = None
        while not self.stopping.is_set():
            for path, (_, task, _) in list(self.devices.items()):
                if task.done():
                    self.devices.pop(path)
                    if not task.cancelled() and task.exception():
                        LOG.error("Input task: %s", task.exception())
            try:
                new_stamp = config_path().stat().st_mtime_ns if config_path().exists() else 0
                if stamp is not None and new_stamp != stamp:
                    await self.reload()
                stamp = new_stamp
                self.config_error = ""
            except (OSError, ValueError) as exc:
                self.config_error = f"Configuration: {exc}"
            await self.scan()
            await asyncio.sleep(1)

    async def close_devices(self):
        tasks = [item[1] for item in self.devices.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.devices.clear()

    async def reload(self):
        async with self.management:
            await self._reload()

    async def _reload(self):
        config = Config.load()  # Validate before disturbing the running configuration.
        enabled = self.gate.enabled
        self.gate.speaking.clear()
        self.changed.set()
        await self.close_devices()
        self.config = config
        self.gate = Gate(config, enabled=enabled)
        self.audio.scope = config.audio_scope
        self.changed.set()
        await self._scan()

    async def connection(self, reader, writer):
        self.clients.add(writer)
        try:
            line = await asyncio.wait_for(reader.readline(), 2)
            request = json.loads(line)
            command = request.get("command")
            if command in ("toggle", "on", "off"):
                self.gate.mode(not self.gate.enabled if command == "toggle" else command == "on")
                self.save_mode()
                self.changed.set()
            elif command == "reload":
                await self.reload()
            elif command == "configure":
                from dataclasses import replace

                changes = request.get("changes", {})
                if set(changes) - {"talk", "toggle"}:
                    raise ValueError("Only talk and toggle can be changed over IPC")
                config = replace(self.config, **changes)
                config.save()
                await self.reload()
            elif command != "status":
                raise ValueError("Unknown command")
            response = self.status()
        except Exception as exc:
            response = {"error": str(exc), "failed": True}
        try:
            writer.write((json.dumps(response) + "\n").encode())
            await writer.drain()
        except (ConnectionError, BrokenPipeError):
            pass
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError, BrokenPipeError):
                await writer.wait_closed()
            self.clients.discard(writer)

    async def run(self):
        runtime = runtime_path()
        # Advisory lock prevents a second daemon from removing the active IPC socket.
        with (runtime / "daemon.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("WayPTT is already running") from None
            mode_file = runtime / "mode.json"
            if mode_file.exists():
                saved = json.loads(mode_file.read_text())
                if type(saved.get("enabled")) is not bool:
                    raise ValueError("Invalid saved mode")
                self.gate.mode(saved["enabled"])
            endpoint = runtime / "control.sock"
            endpoint.unlink(missing_ok=True)
            self.server = await asyncio.start_unix_server(
                self.connection, path=endpoint, limit=8192
            )
            endpoint.chmod(0o600)
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, self.stopping.set)
            tasks = [asyncio.create_task(self.audio_loop()), asyncio.create_task(self.monitor())]
            try:
                stop = asyncio.create_task(self.stopping.wait())
                done, _ = await asyncio.wait([stop, *tasks], return_when=asyncio.FIRST_COMPLETED)
                stop.cancel()
                await asyncio.gather(stop, return_exceptions=True)
                for task in done:
                    if task is not stop:
                        task.result()
            finally:
                self.server.close()
                await self.server.wait_closed()
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await self.close_devices()
                # Active PTT stops muted. Normal mode stops with audio left unchanged.
                if self.gate.enabled:
                    with contextlib.suppress(Exception):
                        await self.audio.apply(True)
                for writer in self.clients:
                    writer.close()
                endpoint.unlink(missing_ok=True)
