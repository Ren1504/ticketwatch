"""Where TicketWatch keeps its files. TICKETWATCH_HOME overrides (used by tests)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
UI_DIR = PACKAGE_DIR / "ui"


def data_dir() -> Path:
    override = os.environ.get("TICKETWATCH_HOME")
    base = Path(override) if override else Path(os.environ.get("APPDATA", Path.home())) / "TicketWatch"
    base.mkdir(parents=True, exist_ok=True)
    return base


def browser_profile_dir() -> Path:
    override = os.environ.get("TICKETWATCH_HOME")
    base = Path(override) if override else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TicketWatch"
    p = base / "browser-profile"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def launch_command(*args: str) -> list[str]:
    """Command line that starts TicketWatch again (packaged .exe or from source)."""
    if is_frozen():
        return [sys.executable, *args]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return [str(pythonw if pythonw.exists() else exe), "-m", "ticketwatch", *args]
