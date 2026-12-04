"""System-tray icon: open the window, check now, pause, quit."""

from __future__ import annotations

import pystray

from ticketwatch import APP_NAME
from ticketwatch.icon import make_icon


class Tray:
    def __init__(self, on_open, on_check, on_toggle_pause, is_paused, on_quit):
        self.is_paused = is_paused
        menu = pystray.Menu(
            pystray.MenuItem(f"Open {APP_NAME}", lambda: on_open(), default=True),
            pystray.MenuItem("Check now", lambda: on_check()),
            pystray.MenuItem("Pause watching", lambda: on_toggle_pause(), checked=lambda _: self.is_paused()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda: on_quit()),
        )
        self.icon = pystray.Icon(APP_NAME, make_icon(64), APP_NAME, menu)
        self._alert = False

    def start(self) -> None:
        self.icon.run_detached()

    def set_alert(self, on: bool) -> None:
        if on != self._alert:
            self._alert = on
            self.icon.icon = make_icon(64, alert=on)

    def set_tooltip(self, text: str) -> None:
        self.icon.title = f"{APP_NAME} · {text}"[:120]

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
