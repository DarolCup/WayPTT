import asyncio
import time
import unittest
from unittest.mock import patch

from wayptt.daemon import Daemon


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_device_probe_does_not_stall_event_loop(self):
        daemon = Daemon()
        heartbeat_delays = []

        def slow_probe(path):
            time.sleep(0.2)
            return None

        async def heartbeat():
            start = time.monotonic()
            await asyncio.sleep(0.02)
            heartbeat_delays.append(time.monotonic() - start)

        with (
            patch("wayptt.daemon.list_devices", return_value=["/dev/input/test"]),
            patch.object(daemon, "probe_device", side_effect=slow_probe),
        ):
            await asyncio.gather(heartbeat(), daemon._scan())
        self.assertLess(heartbeat_delays[0], 0.1)
        self.assertFalse(daemon.devices)
