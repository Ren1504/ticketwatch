"""Start TicketWatch (minimised to the tray) when you sign in to Windows."""

from __future__ import annotations

import subprocess
import sys

from ticketwatch.paths import launch_command

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "TicketWatch"


def set_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command("--minimized")))
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, NAME)
            return True
    except FileNotFoundError:
        return False
