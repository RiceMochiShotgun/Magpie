import sys
from contextlib import suppress

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QSystemTrayIcon

from magpie.style import icon
from magpie.widgets import run_in_background

LONGEST_WAIT_SECONDS = 600
SERVICE = "org.freedesktop.Notifications"


class Notifier(QObject):
    """Shows messages of the system. A click may bring a token that lets the window come forward."""

    clicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.tray: QSystemTrayIcon | None = None

    def show(self, message: str) -> None:
        if sys.platform == "win32":
            self.show_on_windows(message)
        else:
            run_in_background(self.show_on_linux, message)

    def show_on_windows(self, message: str) -> None:
        if not self.tray:
            self.tray = QSystemTrayIcon(icon("app"), self)
            self.tray.messageClicked.connect(lambda: self.clicked.emit(""))
            self.tray.messageClicked.connect(self.tray.hide)
        # Windows only shows messages of apps that have an icon beside the clock.
        self.tray.show()
        self.tray.showMessage("Magpie", message, icon("app"))

    def hide(self) -> None:
        if self.tray:
            self.tray.hide()

    def show_on_linux(self, message: str) -> None:
        # Qt needs an icon beside the clock for this, which GNOME doesn't have.
        from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
        from jeepney.io.blocking import Proxy, open_dbus_connection

        # Some desktops show no notifications, and the queue itself says the same.
        with suppress(Exception), open_dbus_connection("SESSION") as bus:
            address = DBusAddress("/org/freedesktop/Notifications", SERVICE, SERVICE)
            rule = MatchRule(type="signal", interface=SERVICE)
            Proxy(message_bus, bus).AddMatch(rule)
            hints = {"desktop-entry": ("s", "magpie")}
            content = ("Magpie", 0, "magpie", "Magpie", message, ["default", "Open"], hints, -1)
            call = new_method_call(address, "Notify", "susssasa{sv}i", content)
            with bus.filter(rule) as signals:
                [number] = bus.send_and_get_reply(call).body
                token = ""
                while True:
                    signal = bus.recv_until_filtered(signals, timeout=LONGEST_WAIT_SECONDS)
                    name = signal.header.fields[3]
                    if signal.body[0] != number:
                        continue
                    if name == "ActivationToken":
                        token = signal.body[1]
                    elif name == "ActionInvoked":
                        self.clicked.emit(token)
                    elif name == "NotificationClosed":
                        return
