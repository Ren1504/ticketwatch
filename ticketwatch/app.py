"""TicketWatch entry point: window, tray, browser worker and watcher in one process."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import shutil
import socket
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ticketwatch import APP_NAME, autostart
from ticketwatch.api import Api
from ticketwatch.browser import BrowserWorker
from ticketwatch.icon import write_icons
from ticketwatch.notify import Notifier
from ticketwatch.notify.channels import AUMID, register_app_id
from ticketwatch.notify.sound import Siren
from ticketwatch.paths import UI_DIR, browser_profile_dir, data_dir
from ticketwatch.store import Store
from ticketwatch.watcher import Watcher

log = logging.getLogger("ticketwatch")
MUTEX = "TicketWatch.SingleInstance"


def setup_logging() -> None:
    h = RotatingFileHandler(data_dir() / "ticketwatch.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])


# ---------------------------------------------------------------- single instance

def already_running() -> bool:
    if sys.platform != "win32":
        return False
    ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)
    return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def ask_running_instance_to_show() -> bool:
    try:
        port = int((data_dir() / "instance.port").read_text())
        with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
            s.sendall(b"show")
        return True
    except (OSError, ValueError):
        return False


def listen_for_show(on_show) -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(2)
    (data_dir() / "instance.port").write_text(str(srv.getsockname()[1]))

    def loop():
        while True:
            conn, _ = srv.accept()
            with conn:
                if conn.recv(16) == b"show":
                    on_show()

    threading.Thread(target=loop, name="instance", daemon=True).start()


# ---------------------------------------------------------------- webview cache

def drop_stale_ui_cache(storage: Path) -> None:
    """Clear WebView2's page cache when the UI files have changed since the last start.

    pywebview serves ui/ from the same localhost port every run, and its no-store header is lost
    (bottle's static_file replaces it), so WebView2 would keep showing an old page after an update.
    """
    stamp = storage / "ui.stamp"
    files = sorted(p for p in UI_DIR.rglob("*") if p.is_file())
    now = hashlib.sha1("".join(f"{p.name}:{p.stat().st_size}:{p.stat().st_mtime_ns};" for p in files).encode()).hexdigest()
    try:
        if stamp.read_text() == now:
            return
    except OSError:
        pass
    for sub in ("Cache", "Code Cache"):
        shutil.rmtree(storage / "EBWebView" / "Default" / sub, ignore_errors=True)
    storage.mkdir(parents=True, exist_ok=True)
    stamp.write_text(now)


# ---------------------------------------------------------------- the app

class AlarmApi:
    """What the full-screen alarm page can do."""

    def __init__(self, alert: dict, app: "App"):
        self._alert, self._app = alert, app
        self._window = None
        self._siren = None

    def get(self):
        return self._alert

    def open_site(self):
        url = self._alert.get("url")
        if url:
            import webbrowser
            webbrowser.open(url)
        self.dismiss()

    def dismiss(self):
        if self._siren:
            self._siren.stop()
        if self._window:
            try:
                self._window.destroy()
            except Exception:
                pass


class App:
    def __init__(self, minimized: bool):
        import webview

        self.webview = webview
        self.minimized = minimized
        self.quitting = False
        self.store = Store(data_dir())
        self.browser = BrowserWorker(browser_profile_dir(), lambda: self.store.settings)
        self.notifier = Notifier(self.store, show_alarm=self.show_alarm)
        self.watcher = Watcher(self.store, self.browser, self.notifier, on_change=self.on_change)
        self.api = Api(self.store, self.browser, self.watcher, self.notifier, screens=self.screens)
        self.window = None
        self.tray = None
        self._push_timer = None
        self._push_lock = threading.Lock()

    # ------------------------------------------------------------ windows

    def screens(self) -> list[dict]:
        try:
            return [{"n": i + 1, "width": s.width, "height": s.height} for i, s in enumerate(self.webview.screens)]
        except Exception:
            return []

    def show_window(self) -> None:
        if self.window:
            self.window.show()
            self.window.restore()
            self.tray and self.tray.set_alert(False)
            self.push()

    def show_alarm(self, alert: dict) -> None:
        a = self.store.settings["alarm"]
        screens = list(self.webview.screens) or []
        target = screens[0] if screens else None
        want = str(a.get("display", "primary"))
        if want == "secondary" and len(screens) > 1:
            target = screens[1]
        elif want.isdigit() and 0 < int(want) <= len(screens):
            target = screens[int(want) - 1]
        api = AlarmApi(alert, self)
        geo = {}
        if target is not None:
            geo = dict(screen=target, x=target.x, y=target.y, width=target.width, height=target.height)
        api._siren = Siren(a.get("audio_device", ""), float(a.get("minutes", 5)), data_dir()).start()
        api._window = self.webview.create_window(
            f"{APP_NAME} alert", url=str(UI_DIR / "alarm.html"), js_api=api, frameless=True, on_top=True,
            background_color="#C8102E", focus=True, **geo)
        api._window.events.closed += lambda: api._siren.stop()
        if self.tray:
            self.tray.set_alert(True)

    def on_closing(self):
        if self.quitting:
            return True
        if not self.store.settings.get("close_to_tray", True):
            self.quitting = True  # run() finishes shutting down when the window has gone
            return True
        threading.Thread(target=self.window.hide, daemon=True).start()
        return False  # keep running in the tray

    # ------------------------------------------------------------ live updates

    def on_change(self) -> None:
        if self.tray:
            st = self.watcher.status
            self.tray.set_tooltip(st.get("message", ""))
        with self._push_lock:
            if self._push_timer is None:
                self._push_timer = threading.Timer(1.0, self.push)
                self._push_timer.daemon = True
                self._push_timer.start()

    def push(self) -> None:
        with self._push_lock:
            self._push_timer = None
        if self.window:
            try:
                self.window.evaluate_js("window.TW && window.TW.onPush()")
            except Exception:
                pass

    # ------------------------------------------------------------ lifecycle

    def toggle_pause(self) -> None:
        self.store.update_settings({"paused": not self.store.settings.get("paused")})
        self.watcher.check_now()
        self.push()

    def quit(self) -> None:
        if self.window is None and self.tray is None:
            return
        self.quitting = True
        self.watcher.stop()
        self.browser.stop()
        if self.tray:
            self.tray.stop()
            self.tray = None
        w, self.window = self.window, None
        if w:
            try:
                w.destroy()
            except Exception:
                pass

    def run(self) -> None:
        from ticketwatch.tray import Tray

        png, ico = write_icons(data_dir())
        try:  # group the taskbar button as TicketWatch (with its icon), not as Python
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
        except (AttributeError, OSError):
            pass
        try:
            register_app_id(png)
            autostart.set_enabled(bool(self.store.settings.get("autostart", True)))
        except OSError as e:
            log.warning("registry setup failed: %s", e)
        self.window = self.webview.create_window(
            APP_NAME, url=str(UI_DIR / "index.html"), js_api=self.api, width=1320, height=880,
            min_size=(960, 660), background_color="#0E0F13", hidden=self.minimized)
        self.window.events.closing += self.on_closing
        self.tray = Tray(on_open=self.show_window, on_check=self.watcher.check_now, on_toggle_pause=self.toggle_pause,
                         is_paused=lambda: bool(self.store.settings.get("paused")), on_quit=self.quit)
        self.tray.start()
        listen_for_show(self.show_window)
        self.browser.start()
        self.watcher.start()
        drop_stale_ui_cache(data_dir() / "webview")
        self.webview.start(gui="edgechromium", icon=str(ico), debug="--debug" in sys.argv, private_mode=False,
                           storage_path=str(data_dir() / "webview"))
        self.quit()


# ---------------------------------------------------------------- command line

def check_once() -> None:
    """Run one check of every watch without the window and print what it finds."""
    store = Store(data_dir())
    browser = BrowserWorker(browser_profile_dir(), lambda: store.settings)
    browser.start()
    notifier = Notifier(store)
    watcher = Watcher(store, browser, notifier)
    watcher.cycle()
    for a in store.alerts[:20]:
        print(time.strftime("%d %b %H:%M", time.localtime(a["time"])), a["title"])
    print(json.dumps(store.data["status"], indent=1)[:3000])
    browser.stop()


def main() -> None:
    ap = argparse.ArgumentParser(prog="ticketwatch", description=__doc__)
    ap.add_argument("--minimized", action="store_true", help="start in the tray (used at Windows sign-in)")
    ap.add_argument("--check-once", action="store_true", help="check every watch once, print results, exit")
    ap.add_argument("--debug", action="store_true", help="open the web inspector")
    args = ap.parse_args()
    setup_logging()
    if args.check_once:
        check_once()
        return
    if already_running():
        if not ask_running_instance_to_show():
            ctypes.windll.user32.MessageBoxW(None, f"{APP_NAME} is already running in the tray.", APP_NAME, 0x40)
        return
    App(minimized=args.minimized).run()


if __name__ == "__main__":
    main()
