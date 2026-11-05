"""StatusNotifierItem and DBusMenu integration, independent of a GUI toolkit."""

# D-Bus signatures in annotations are interpreted by dbus-fast, not Python.
# ruff: noqa: F722, F821
import asyncio
import contextlib
import logging
import signal as posix_signal
import sys
from pathlib import Path

from dbus_fast import Message, MessageType, PropertyAccess, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_property, method, signal

from .cli import request

LOG = logging.getLogger(__name__)
SNI = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
WATCHER = "org.kde.StatusNotifierWatcher"
LABELS = {
    "off": "PTT выключен",
    "muted": "PTT включён",
    "talking": "PTT включён",
    "offline": "Демон PTT остановлен",
}


def node(identifier, label, children=(), enabled=True):
    props = {
        "label": Variant("s", label),
        "enabled": Variant("b", enabled),
        "visible": Variant("b", True),
    }
    if children:
        props["children-display"] = Variant("s", "submenu")
    return [identifier, props, [Variant("(ia{sv}av)", child) for child in children]]


class TrayMenu(ServiceInterface):
    def __init__(self, app):
        super().__init__(MENU)
        self.app = app
        self.revision = 1

    def tree(self):
        state = self.app.state
        online = state.get("state") != "offline"
        return node(
            0,
            "",
            [
                node(1, state.get("error") or LABELS.get(state["state"], "WayPTT"), enabled=False),
                node(
                    2,
                    "Выключить режим PTT" if state.get("enabled") else "Включить режим PTT",
                    enabled=online,
                ),
                node(3, "Сочетание: " + state.get("toggle", "—"), enabled=online),
                node(4, "Кнопка разговора: " + state.get("talk", "—"), enabled=online),
                node(5, "Перечитать конфиг", enabled=online),
                node(6, "Запустить демон", enabled=not online),
                node(7, "Завершить WayPTT"),
            ],
        )

    def find(self, identifier):
        for item in [self.tree(), *[v.value for v in self.tree()[2]]]:
            if item[0] == identifier:
                return item
        return [identifier, {}, []]

    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> "u":
        return 3

    @dbus_property(access=PropertyAccess.READ)
    def TextDirection(self) -> "s":
        return "ltr"

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s":
        return "normal"

    @dbus_property(access=PropertyAccess.READ)
    def IconThemePath(self) -> "as":
        return []

    @method()
    def GetLayout(self, parentId: "i", recursionDepth: "i", propertyNames: "as") -> "u(ia{sv}av)":
        def filter_node(item, depth):
            props = {k: v for k, v in item[1].items() if not propertyNames or k in propertyNames}
            children = (
                []
                if depth == 0
                else [Variant("(ia{sv}av)", filter_node(v.value, depth - 1)) for v in item[2]]
            )
            return [item[0], props, children]

        return [self.revision, filter_node(self.find(parentId), recursionDepth)]

    @method()
    def GetGroupProperties(self, ids: "ai", propertyNames: "as") -> "a(ia{sv})":
        return [
            [
                i,
                {
                    k: v
                    for k, v in self.find(i)[1].items()
                    if not propertyNames or k in propertyNames
                },
            ]
            for i in ids
        ]

    @method()
    def GetProperty(self, id: "i", name: "s") -> "v":
        return self.find(id)[1].get(name, Variant("s", ""))

    @method()
    def Event(self, id: "i", eventId: "s", data: "v", timestamp: "u"):
        if eventId == "clicked" and id in range(2, 8):
            self.app.spawn(self.app.action(id))

    @method()
    def EventGroup(self, events: "a(isvu)") -> "ai":
        for identifier, event, data, timestamp in events:
            self.Event(identifier, event, data, timestamp)
        return []

    @method()
    def AboutToShow(self, id: "i") -> "b":
        return False

    @method()
    def AboutToShowGroup(self, ids: "ai") -> "aiai":
        return [[], []]

    @signal()
    def LayoutUpdated(self, revision, parent) -> "ui":
        return [revision, parent]

    @signal()
    def ItemsPropertiesUpdated(self, updated, removed) -> "a(ia{sv})a(ias)":
        return [updated, removed]


class TrayItem(ServiceInterface):
    def __init__(self, app):
        super().__init__(SNI)
        self.app = app

    @dbus_property(access=PropertyAccess.READ)
    def Category(self) -> "s":
        return "Hardware"

    @dbus_property(access=PropertyAccess.READ)
    def Id(self) -> "s":
        return "wayptt"

    @dbus_property(access=PropertyAccess.READ)
    def Title(self) -> "s":
        return "WayPTT"

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> "s":
        # Active keeps the icon visible even when smart-tray hides passive apps.
        return "Active"

    @dbus_property(access=PropertyAccess.READ)
    def WindowId(self) -> "u":
        return 0

    @dbus_property(access=PropertyAccess.READ)
    def ItemIsMenu(self) -> "b":
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Menu(self) -> "o":
        return "/MenuBar"

    @dbus_property(access=PropertyAccess.READ)
    def IconName(self) -> "s":
        return str(Path(__file__).parent / "icons" / "ptt.svg")

    @dbus_property(access=PropertyAccess.READ)
    def IconPixmap(self) -> "a(iiay)":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def AttentionIconName(self) -> "s":
        return self.IconName

    @dbus_property(access=PropertyAccess.READ)
    def AttentionIconPixmap(self) -> "a(iiay)":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def OverlayIconName(self) -> "s":
        return ""

    @dbus_property(access=PropertyAccess.READ)
    def OverlayIconPixmap(self) -> "a(iiay)":
        return []

    @dbus_property(access=PropertyAccess.READ)
    def ToolTip(self) -> "(sa(iiay)ss)":
        state = self.app.state
        text = state.get("error") or LABELS.get(state["state"], "WayPTT")
        text += f"\nПереключение: {state.get('toggle', '—')}\nГоворить: {state.get('talk', '—')}"
        text += "\nЛКМ: переключить PTT · ПКМ: настройки"
        return [self.IconName, [], "WayPTT", text]

    @method()
    def Activate(self, x: "i", y: "i"):
        self.app.spawn(self.app.action(2))

    @method()
    def SecondaryActivate(self, x: "i", y: "i"):
        pass

    @method()
    def ContextMenu(self, x: "i", y: "i"):
        # Hosts render the exported DBusMenu at /MenuBar.
        pass

    @method()
    def Scroll(self, delta: "i", orientation: "s"):
        pass

    @signal()
    def NewIcon(self):
        pass

    @signal()
    def NewToolTip(self):
        pass

    @signal()
    def NewStatus(self, status) -> "s":
        return status


class Tray:
    def __init__(self):
        self.state = {"state": "offline"}
        self.item = TrayItem(self)
        self.menu = TrayMenu(self)
        self.stopping = asyncio.Event()
        self.tasks = set()
        self.registered_owner = None
        self.bus = None
        self.editing = False

    def spawn(self, coroutine):
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)

        def done(task):
            self.tasks.discard(task)
            if not task.cancelled() and task.exception():
                LOG.error("Tray action: %s", task.exception())

        task.add_done_callback(done)

    async def action(self, identifier):
        if identifier == 2:
            await asyncio.to_thread(request, "toggle")
        elif identifier in (3, 4):
            if self.editing:
                return
            self.editing = True
            try:
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "wayptt.cli",
                    "edit-toggle" if identifier == 3 else "edit-talk",
                )
                await process.wait()
            finally:
                self.editing = False
        elif identifier == 5:
            await asyncio.to_thread(request, "reload")
        elif identifier in (6, 7):
            process = await asyncio.create_subprocess_exec(
                "systemctl", "--user", "start" if identifier == 6 else "stop", "wayptt.service"
            )
            if await process.wait():
                raise RuntimeError("Failed to control wayptt.service")
            if identifier == 7:
                self.stopping.set()

    async def register(self):
        # Re-register after a shell restart without adding duplicate items every poll.
        response = await self.bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="GetNameOwner",
                signature="s",
                body=[WATCHER],
            )
        )
        owner = response.body[0] if response.message_type != MessageType.ERROR else None
        if not owner:
            self.registered_owner = None
        elif owner != self.registered_owner:
            response = await self.bus.call(
                Message(
                    destination=WATCHER,
                    path="/StatusNotifierWatcher",
                    interface=WATCHER,
                    member="RegisterStatusNotifierItem",
                    signature="s",
                    body=[self.bus.unique_name],
                )
            )
            if response.message_type == MessageType.ERROR:
                raise RuntimeError(str(response.body))
            self.registered_owner = owner

    async def run(self):
        self.bus = await MessageBus().connect()
        name = await self.bus.request_name("org.kde.StatusNotifierItem.wayptt")
        from dbus_fast.constants import RequestNameReply

        if name not in (RequestNameReply.PRIMARY_OWNER, RequestNameReply.ALREADY_OWNER):
            self.bus.disconnect()
            raise RuntimeError("WayPTT tray is already running")
        self.bus.export("/StatusNotifierItem", self.item)
        self.bus.export("/MenuBar", self.menu)
        loop = asyncio.get_running_loop()
        for sig in (posix_signal.SIGINT, posix_signal.SIGTERM):
            loop.add_signal_handler(sig, self.stopping.set)
        try:
            while not self.stopping.is_set():
                try:
                    state = await asyncio.to_thread(request, "status")
                except (OSError, RuntimeError) as exc:
                    state = {"state": "offline", "error": str(exc)}
                # Avoid menu rebuilds on irrelevant input discovery changes.
                state = {
                    k: state[k]
                    for k in ("state", "enabled", "error", "toggle", "talk")
                    if k in state
                }
                # The tray shows the mode only; holding talk never changes its appearance.
                if state.get("state") == "talking":
                    state["state"] = "muted"
                if state != self.state:
                    self.state = state
                    self.item.NewToolTip()
                    self.item.emit_properties_changed({"ToolTip": self.item.ToolTip})
                    self.menu.revision += 1
                    self.menu.LayoutUpdated(self.menu.revision, 0)
                await self.register()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.stopping.wait(), 0.5)
        finally:
            for task in self.tasks:
                task.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            self.bus.disconnect()

