import asyncio
import shutil
import unittest
from unittest.mock import AsyncMock, patch

from dbus_fast import Message, MessageType
from dbus_fast.aio import MessageBus
from dbus_fast.signature import SignatureTree

from wayptt.tray import Tray


class TrayTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(shutil.which("dbus-daemon"), "dbus-daemon required")
    async def test_menu_and_properties_over_private_dbus(self):
        # Use a private bus; never register test icons in the desktop's real tray.
        daemon = await asyncio.create_subprocess_exec(
            "dbus-daemon", "--session", "--nofork", "--print-address=1",
            stdout=asyncio.subprocess.PIPE,
        )
        server = client = None
        try:
            address = (await asyncio.wait_for(daemon.stdout.readline(), 5)).decode().strip()
            server = await MessageBus(bus_address=address).connect()
            client = await MessageBus(bus_address=address).connect()
            app = Tray()
            server.export("/StatusNotifierItem", app.item)
            server.export("/MenuBar", app.menu)
            response = await asyncio.wait_for(client.call(Message(
                destination=server.unique_name,
                path="/MenuBar",
                interface="com.canonical.dbusmenu",
                member="GetLayout",
                signature="iias",
                body=[0, -1, []],
            )), 5)
            self.assertEqual(response.message_type, MessageType.METHOD_RETURN)
            SignatureTree("u(ia{sv}av)").verify(response.body)
            response = await asyncio.wait_for(client.call(Message(
                destination=server.unique_name,
                path="/StatusNotifierItem",
                interface="org.freedesktop.DBus.Properties",
                member="GetAll",
                signature="s",
                body=["org.kde.StatusNotifierItem"],
            )), 5)
            self.assertEqual(response.message_type, MessageType.METHOD_RETURN)
            self.assertEqual(response.body[0]["Status"].value, "Active")
            self.assertEqual(response.body[0]["Menu"].value, "/MenuBar")
        finally:
            for bus in (client, server):
                if bus:
                    bus.disconnect()
                    await bus.wait_for_disconnect()
            daemon.terminate()
            await daemon.wait()

    def test_menu_wire_format_and_offline_actions(self):
        app = Tray()
        # GetLayout is a D-Bus decorator: call the original function for wire validation.
        layout = app.menu.GetLayout.__wrapped__(app.menu, 0, -1, [])
        SignatureTree("u(ia{sv}av)").verify(layout)
        items = {v.value[0]: v.value[1] for v in layout[1][2]}
        self.assertFalse(items[2]["enabled"].value)
        self.assertTrue(items[6]["enabled"].value)
        app.state = {
            "state": "muted",
            "enabled": True,
            "talk": "BTN_SIDE",
            "toggle": "KEY_LEFTMETA+KEY_U",
        }
        layout = app.menu.GetLayout.__wrapped__(app.menu, 0, 1, ["label", "enabled"])
        SignatureTree("u(ia{sv}av)").verify(layout)
        items = {v.value[0]: v.value[1] for v in layout[1][2]}
        self.assertIn("Выключить", items[2]["label"].value)
        self.assertFalse(items[6]["enabled"].value)
        SignatureTree("(sa(iiay)ss)").verify([app.item.ToolTip])

    async def test_toggle_and_reload_are_dispatched_to_daemon(self):
        app = Tray()
        with patch("wayptt.tray.request") as request:
            await app.action(2)
            request.assert_called_once_with("toggle")
            request.reset_mock()
            await app.action(5)
            request.assert_called_once_with("reload")

    async def test_quit_stops_daemon_before_closing_icon(self):
        app = Tray()
        process = AsyncMock()
        process.wait.return_value = 0
        with patch("wayptt.tray.asyncio.create_subprocess_exec", return_value=process) as launch:
            await app.action(7)
            launch.assert_awaited_once_with("systemctl", "--user", "stop", "wayptt.service")
            self.assertTrue(app.stopping.is_set())

    async def test_cannot_open_duplicate_binding_dialogs(self):
        app = Tray()
        app.editing = True
        with patch("wayptt.tray.asyncio.create_subprocess_exec") as launch:
            await app.action(3)
            launch.assert_not_called()

