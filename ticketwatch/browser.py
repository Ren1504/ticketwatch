"""One real browser (Microsoft Edge via Playwright), owned by one thread.

Playwright's sync API must be used from the thread that started it, so every
page job — watcher checks and UI requests alike — is queued here. UI jobs
(priority 0) jump ahead of background checks (priority 1).

A real, visible browser parked off-screen gets blocked far less than a
headless one, which BookMyShow answers with 403.
"""

from __future__ import annotations

import itertools
import logging
import queue
import threading
from concurrent.futures import Future
from pathlib import Path

log = logging.getLogger(__name__)

UI = 0
BACKGROUND = 1


class BrowserWorker(threading.Thread):
    def __init__(self, profile_dir: Path, get_settings):
        super().__init__(name="browser", daemon=True)
        self.profile_dir = Path(profile_dir)
        self.get_settings = get_settings
        self.jobs: queue.PriorityQueue = queue.PriorityQueue()
        self.seq = itertools.count()
        self._pw = None
        self._ctx = None
        self._page = None
        self._launched_with = None
        self.error: str | None = None

    def submit(self, fn, priority: int = BACKGROUND) -> Future:
        fut: Future = Future()
        self.jobs.put((priority, next(self.seq), fn, fut))
        return fut

    def stop(self) -> None:
        self.jobs.put((-1, next(self.seq), None, None))

    # ------------------------------------------------------------ thread

    def run(self) -> None:
        while True:
            _, _, fn, fut = self.jobs.get()
            if fn is None:
                self._close()
                self._stop_playwright()
                return
            if not fut.set_running_or_notify_cancel():
                continue
            for attempt in (1, 2):
                try:
                    page = self._ensure_page()
                    fut.set_result(fn(page))
                    break
                except Exception as e:  # noqa: BLE001 — reported to the caller
                    if attempt == 1 and _browser_gone(e):
                        log.warning("browser closed, relaunching: %s", e)
                        self._close()
                        continue
                    fut.set_exception(e)
                    break

    def _ensure_page(self):
        settings = self.get_settings().get("browser", {})
        want = (settings.get("channel") or "msedge", bool(settings.get("visible")))
        if self._ctx is not None and want != self._launched_with:
            self._close()
        if self._ctx is None:
            self._launch(*want)
        if self._page is None or self._page.is_closed():
            self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        return self._page

    def _launch(self, channel: str, visible: bool) -> None:
        from playwright.sync_api import sync_playwright

        if self._pw is None:
            self._pw = sync_playwright().start()
        args = ["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check"]
        if not visible:
            args.append("--window-position=-32000,-32000")
        opts = dict(headless=False, args=args, ignore_default_args=["--enable-automation"],
                    viewport={"width": 1366, "height": 900}, locale="en-IN", timezone_id="Asia/Kolkata")
        last = None
        for ch in (channel, "chrome", None):  # Edge, then Chrome, then Playwright's own Chromium
            try:
                self._ctx = self._pw.chromium.launch_persistent_context(
                    str(self.profile_dir / (ch or "chromium")), channel=ch, **opts)
                self._launched_with = (channel, visible)
                self.error = None
                log.info("browser started (%s)", ch or "chromium")
                return
            except Exception as e:  # noqa: BLE001
                last = e
        self.error = f"Couldn't start a browser: {last}"
        raise RuntimeError(self.error)

    def _close(self) -> None:
        try:
            if self._ctx is not None:
                self._ctx.close()
        except Exception:
            pass
        self._ctx = self._page = None
        self._launched_with = None

    def _stop_playwright(self) -> None:
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self._pw = None


def _browser_gone(e: Exception) -> bool:
    text = str(e).lower()
    return "has been closed" in text or "target closed" in text or "browser closed" in text or "connection closed" in text
