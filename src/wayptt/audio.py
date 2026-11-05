"""Async audio control: never blocks forwarding mouse events."""

import asyncio
import contextlib
import json


async def run(*args):
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), 3)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode:
        raise RuntimeError(err.decode().strip() or f"{args[0]} exited {proc.returncode}")
    return out.decode()


class Audio:
    def __init__(self, scope="all"):
        self.scope = scope
        self.controlled = set()

    async def apply(self, muted, force=False):
        sources = json.loads(await run("pactl", "--format=json", "list", "sources"))
        if self.scope == "default":
            default = (await run("pactl", "get-default-source")).strip()
            sources = [s for s in sources if s["name"] == default or s["name"] in self.controlled]
        else:
            sources = [
                s
                for s in sources
                if s.get("monitor_of_sink") in (None, "", "n/a", 4294967295)
                and not s["name"].endswith(".monitor")
                and s.get("properties", {}).get("device.class") != "monitor"
            ]
        if not sources:
            raise RuntimeError("No capture sources found")
        for source in sources:
            name = source["name"]
            if force or bool(source["mute"]) != muted:
                await run("pactl", "set-source-mute", name, "1" if muted else "0")
            self.controlled.add(name)
