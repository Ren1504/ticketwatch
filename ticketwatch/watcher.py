"""Background loop: check every active watch on every site and date, then alert on changes."""

from __future__ import annotations

import logging
import random
import threading
import time
from datetime import datetime

from ticketwatch.browser import BACKGROUND
from ticketwatch.diff import filter_snapshot, diff
from ticketwatch.matching import format_tags
from ticketwatch.models import OPEN, SITE_NAMES, Blocked, Unreadable
from ticketwatch.notify import compose
from ticketwatch.sites import SITES, bookmyshow as bms, district

log = logging.getLogger(__name__)
PAGE_TIMEOUT = 180
DISTRICT_LOOKUP_EVERY = 3600


def today() -> str:
    return datetime.now().strftime("%Y%m%d")


class Watcher(threading.Thread):
    def __init__(self, store, browser, notifier, on_change=lambda: None):
        super().__init__(name="watcher", daemon=True)
        self.store, self.browser, self.notifier, self.on_change = store, browser, notifier, on_change
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.status = {"state": "starting", "message": "Starting…", "last_cycle": None, "next_cycle": None}

    # ------------------------------------------------------------ control

    def check_now(self) -> None:
        self.wake.set()

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()

    def _set(self, state: str, message: str, **extra) -> None:
        self.status.update(state=state, message=message, **extra)
        self.on_change()

    def _sleep(self, seconds: float) -> bool:
        """Wait, waking early for 'check now' or stop. True if woken."""
        woke = self.wake.wait(seconds)
        self.wake.clear()
        return woke

    def run(self) -> None:
        self._sleep(2)  # let the window open first
        while not self.stopping.is_set():
            if self.store.settings.get("paused"):
                self._set("paused", "Paused", next_cycle=None)
                self._sleep(3600)
                continue
            try:
                self.cycle()
            except Exception as e:  # never let the loop die
                log.exception("check cycle failed")
                self._set("error", f"Check failed: {e}")
            interval = float(self.store.settings.get("interval_minutes", 5)) * 60
            wait = max(60.0, interval * random.uniform(0.85, 1.15))
            if not self.stopping.is_set():
                self._set(self.status["state"] if self.status["state"] == "error" else "idle",
                          self.status["message"] if self.status["state"] == "error" else "Watching",
                          last_cycle=time.time(), next_cycle=time.time() + wait)
                self._sleep(wait)

    # ------------------------------------------------------------ checking

    def cycle(self) -> None:
        jobs = []
        for w in list(self.store.watches):
            if not w.get("active", True):
                continue
            dates = [d for d in w["dates"] if d >= today()]
            if not dates:
                self.store.save_watch({**w, "active": False, "finished": True})
                continue
            for site in w.get("sites", ["bms"]):
                for d in dates:
                    jobs.append((w["id"], site, d))
        if not jobs:
            self._set("idle", "No active watches")
            return
        for n, (watch_id, site, date) in enumerate(jobs, 1):
            if self.stopping.is_set():
                return
            w = self.store.get_watch(watch_id)
            if not w or not w.get("active", True):
                continue
            self._set("checking", f"Checking {w['movie']['title']} on {SITE_NAMES.get(site, site)} ({n}/{len(jobs)})")
            self.check(w, site, date)
            if n < len(jobs):
                self.stopping.wait(random.uniform(3, 8))  # be gentle between pages

    def check(self, w: dict, site: str, date: str) -> list[dict]:
        """One page check. Returns the alerts it raised."""
        movie, city = w["movie"], w["city"]
        if site == "district" and not movie.get("district"):
            movie = self._find_on_district(w)
            if not movie:
                self.store.set_status(w["id"], site, date, status="not_listed",
                                      message="Not on District yet; looking again hourly")
                return []
        try:
            if site == "bms":
                languages = self._languages(w)
            else:  # District lists its languages on the page itself
                languages = [l.lower() for l in w.get("languages") or []] or None
            pages = len(languages) + 1 if languages else 4
            snap = self.browser.submit(lambda page: SITES[site].check(page, movie, city, date, languages),
                                       BACKGROUND).result(timeout=PAGE_TIMEOUT * pages)
        except Blocked as e:
            self.store.set_status(w["id"], site, date, status="blocked", message=f"{e}; retrying next round")
            return []
        except Unreadable as e:
            self.store.set_status(w["id"], site, date, status="error", message=str(e))
            return []
        except Exception as e:
            log.warning("check %s %s %s failed: %s", movie["title"], site, date, e)
            self.store.set_status(w["id"], site, date, status="error", message=f"{type(e).__name__}: {e}"[:200])
            return []
        return self.process(w, site, date, snap)

    def _languages(self, w: dict) -> list[str]:
        """Languages to load on BookMyShow: the watch's filter, else every language the movie is in."""
        if w.get("languages"):
            return [l.lower() for l in w["languages"]]
        code = w["movie"].get("bms", {}).get("code", "")
        key = f"bms-languages|{code}"
        hit = self.store.cache_get(key, 86400)
        if hit:
            return hit
        try:
            langs = self.browser.submit(
                lambda page: bms.fetch_languages(page, w["movie"], w["city"]["bms"]), BACKGROUND
            ).result(timeout=PAGE_TIMEOUT)
        except Exception as e:
            log.warning("language lookup for %s failed: %s", w["movie"]["title"], e)
            langs = []
        if not langs and w["movie"].get("language"):
            langs = [x.strip().lower() for x in w["movie"]["language"].split(",")
                     if x.strip().lower() in bms.LANGUAGES]
        if langs:
            self.store.cache_put(key, langs)
        return langs

    def process(self, w: dict, site: str, date: str, snap) -> list[dict]:
        city = w["city"]
        if snap.theatres or snap.city_cinemas:
            seen = [{"name": t.name, "id": t.id, "distance_km": t.distance_km,
                     "tags": sorted({tag for s in t.shows for tag in format_tags(s.format, s.screen)})}
                    for t in snap.theatres]
            self.store.add_to_catalogue(city["bms"], site, seen + snap.city_cinemas, city["name"])
        key = self.store.key(w["id"], site, date)
        filtered = filter_snapshot(snap, w, city["name"])
        events, state = diff(self.store.get_state(key), filtered, city["name"])
        self.store.put_check(key, state, snap.to_dict())
        self.store.set_status(w["id"], site, date, status=snap.status,
                              theatres=len(filtered.theatres), shows=sum(len(t.shows) for t in filtered.theatres),
                              message="")
        alerts = []
        for e in events:
            if e["kind"] == "baseline":
                continue
            alert = compose(e, w, site, date, snap.url)
            if self.store.recent_alert_like(w["id"], date, alert["kind"], alert["theatre"], alert["times"], city["name"]):
                continue  # the other site already announced this
            alert["sent"] = self.notifier.dispatch(alert)
            alerts.append(self.store.add_alert(alert))
        if alerts or snap.status == OPEN:
            self.on_change()
        return alerts

    def _find_on_district(self, w: dict) -> dict | None:
        key = f"district-lookup|{w['id']}"
        if self.store.cache_get(key, DISTRICT_LOOKUP_EVERY) is not None:
            return None
        found = self.browser.submit(
            lambda page: district.find_movie(page, w["movie"]["title"], w["city"]["district"]), BACKGROUND
        ).result(timeout=PAGE_TIMEOUT)
        self.store.cache_put(key, bool(found))
        if not found:
            return None
        w = self.store.save_watch({**w, "movie": {**w["movie"], "district": found}})
        return w["movie"]
