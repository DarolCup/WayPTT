import json
import unittest
from unittest.mock import AsyncMock, patch

from wayptt.audio import Audio


class AudioTests(unittest.IsolatedAsyncioTestCase):
    async def test_mutes_capture_sources_but_never_monitors(self):
        sources = [
            {"name": "mic", "mute": False},
            {"name": "out.monitor", "mute": False},
            {"name": "other", "mute": False, "monitor_of_sink": 1},
            {"name": "monitor", "mute": False, "properties": {"device.class": "monitor"}},
        ]
        with patch("wayptt.audio.run", new=AsyncMock(side_effect=[json.dumps(sources), ""])) as run:
            await Audio().apply(True)
            self.assertEqual(run.await_count, 2)
            self.assertEqual(run.call_args.args, ("pactl", "set-source-mute", "mic", "1"))

    async def test_default_switch_still_mutes_previously_controlled_source(self):
        a = Audio("default")
        a.controlled.add("old")
        sources = [
            {"name": "old", "mute": False},
            {"name": "new", "mute": False},
            {"name": "unrelated", "mute": False},
        ]
        with patch(
            "wayptt.audio.run", new=AsyncMock(side_effect=[json.dumps(sources), "new\n", "", ""])
        ) as run:
            await a.apply(True)
            self.assertEqual(run.await_count, 4)
            self.assertEqual(a.controlled, {"old", "new"})

    async def test_no_sources_reports_failure(self):
        with patch("wayptt.audio.run", new=AsyncMock(return_value="[]")):
            with self.assertRaisesRegex(RuntimeError, "No capture"):
                await Audio().apply(True)

    async def test_external_unmute_is_corrected(self):
        with patch(
            "wayptt.audio.run",
            new=AsyncMock(side_effect=[json.dumps([{"name": "mic", "mute": False}]), ""]),
        ) as run:
            await Audio().apply(True)
            self.assertEqual(run.call_args.args[-1], "1")
