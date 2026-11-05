import unittest
from unittest.mock import AsyncMock, Mock, patch

from wayptt.core import Config
from wayptt.daemon import Daemon


class IPCTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnected_waybar_client_is_cleaned_up(self):
        with patch("wayptt.daemon.Config.load", return_value=Config()):
            daemon = Daemon()
        reader = Mock(readline=AsyncMock(return_value=b'{"command":"status"}\n'))
        writer = Mock(
            drain=AsyncMock(side_effect=BrokenPipeError),
            wait_closed=AsyncMock(side_effect=BrokenPipeError),
        )
        await daemon.connection(reader, writer)
        writer.close.assert_called_once()
        self.assertFalse(daemon.clients)
