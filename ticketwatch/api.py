"""Methods the HTML UI calls through pywebview (window.pywebview.api.<name>)."""

from __future__ import annotations

import functools
import logging
import time
import webbrowser
from datetime import datetime

from ticketwatch import __version__, autostart
from ticketwatch.browser import UI
from ticketwatch.diff import filter_snapshot
from ticketwatch.matching import FORMAT_CHOICES, TIME_WINDOWS, format_tags, same_theatre
from ticketwatch.models import OPEN, SITE_NAMES, Snapshot
from ticketwatch.notify import CHANNEL_NAMES, KIND_LABELS, pretty_date
from ticketwatch.notify.sound import output_devices
from ticketwatch.recommend import recommended_movies, recommended_shows, recommended_theatres, theatre_list
from ticketwatch.sites import bookmyshow

log = logging.getLogger(__name__)
MOVIES_MAX_AGE = 6 * 3600
UI_TIMEOUT = 120


def _ok(**data) -> dict:
    return {"ok": True, **data}


def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


def safe(fn):
    """Return errors to the UI as {"ok": false, "error"} instead of rejected promises."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            log.exception("api %s failed", fn.__name__)
            return _fail(str(e) or type(e).__name__)
    return wrapper


class Api:
    def __init__(self, store, browser, watcher, notifier, screens=lambda: []):
        self._store, self._browser, self._watcher, self._notifier = store, browser, watcher, notifier
        self._screens = screens

    # ------------------------------------------------------------ state

    @safe
    def bootstrap(self):
        return _ok(
            version=__version__, settings=self._store.public_settings(), cities=self._store.cities(),
            channels=CHANNEL_NAMES, kinds=KIND_LABELS, formats=list(FORMAT_CHOICES), times=list(TIME_WINDOWS),
            languages=["English", "Tamil", "Hindi", "Telugu", "Malayalam", "Kannada"],
            devices=output_devices(), screens=self._screens(), **self._live(),
        )

    @safe
    def refresh(self):
        return _ok(**self._live())

    def _live(self) -> dict:
        return {
            "watches": [self._summary(w) for w in self._store.watches],
            "status": self._watcher.status,
            "unread": sum(1 for a in self._store.alerts if not a.get("read")),
            "browser_error": self._browser.error,
        }

    def _summary(self, w: dict) -> dict:
        st = self._store.data["status"].get(w["id"], {})
        rows = [(site, date, s) for site, per in st.items() for date, s in per.items() if date in w["dates"]]
        open_rows = [r for r in rows if r[2].get("status") == OPEN]
        problem = next((r for r in rows if r[2].get("status") in ("blocked", "error")), None)
        if not w.get("active", True):
            label, tone = ("Finished" if w.get("finished") else "Paused"), "muted"
        elif open_rows:
            n = max(r[2].get("theatres", 0) for r in open_rows)
            label, tone = f"Open · {n} theatre{'s' if n != 1 else ''}", "open"
        elif problem:
            label, tone = ("Blocked, retrying" if problem[2]["status"] == "blocked" else "Check failed"), "warn"
        elif rows:
            label, tone = "Not open yet", "muted"
        else:
            label, tone = "Waiting for first check", "muted"
        last = max((r[2].get("at", 0) for r in rows), default=None)
        count = max((r[2].get("theatres", 0) for r in open_rows), default=0) if tone == "open" else None
        return {**w, "summary": {"label": label, "tone": tone, "last_checked": last, "count": count,
                                 "problem": problem[2].get("message") if problem else ""}}

    # ------------------------------------------------------------ movies

    def _movies(self, city: dict) -> list[dict]:
        key = f"movies|{city['bms']}"
        hit = self._store.cache_get(key, MOVIES_MAX_AGE)
        if hit is not None:
            return hit
        found = self._browser.submit(lambda page: bookmyshow.discover(page, city["bms"]), UI).result(timeout=UI_TIMEOUT)
        if found["movies"]:
            self._store.cache_put(key, found["movies"])
        return found["movies"]

    @safe
    def search_movies(self, query: str, city: dict):
        q = (query or "").strip()
        if "bookmyshow.com" in q:
            m = bookmyshow.movie_from_url(q)
            return _ok(movies=[m] if m else []) if m else _fail("That doesn't look like a BookMyShow movie link.")
        movies = self._movies(city)
        words = q.lower().split()
        hits = [m for m in movies if all(w in m["title"].lower() for w in words)]
        hits.sort(key=lambda m: (not m["title"].lower().startswith(q.lower()), m.get("status") != "upcoming"))
        return _ok(movies=hits[:12])

    @safe
    def recommended_movies(self, city: dict):
        return _ok(movies=recommended_movies(self._movies(city), self._store.watches))

    # ------------------------------------------------------------ theatres

    def _theatres(self, city: dict) -> dict:
        favs = self._store.settings["favourites"].get(city["bms"], [])
        rows = theatre_list(self._store.catalogue(city["bms"]), favs, self._store.watches, city["name"])
        return {"theatres": rows, "recommended": recommended_theatres(rows)}

    @safe
    def theatres(self, city: dict):
        return _ok(**self._theatres(city))

    @safe
    def preview(self, movie: dict, city: dict, date: str):
        """Load the showtimes page now, to fill the theatre list with what's really showing."""
        snap = self._browser.submit(lambda page: bookmyshow.check(page, movie, city, date), UI).result(timeout=UI_TIMEOUT)
        if snap.theatres or snap.city_cinemas:
            seen = [{"name": t.name, "id": t.id, "tags": sorted({x for s in t.shows for x in format_tags(s.format, s.screen)})}
                    for t in snap.theatres]
            self._store.add_to_catalogue(city["bms"], "bms", seen + snap.city_cinemas, city["name"])
        return _ok(status=snap.status, count=len(snap.theatres), **self._theatres(city))

    @safe
    def toggle_favourite(self, city: dict, name: str):
        with self._store.lock:
            favs = self._store.settings["favourites"].setdefault(city["bms"], [])
            match = next((f for f in favs if same_theatre(f, name, city["name"])), None)
            if match:
                favs.remove(match)
            else:
                favs.append(name)
            self._store.save("settings")
        return _ok(favourite=match is None)

    # ------------------------------------------------------------ watches

    @safe
    def save_watch(self, watch: dict):
        if not watch.get("movie", {}).get("bms", {}).get("code"):
            return _fail("Pick a movie first.")
        if not watch.get("dates"):
            return _fail("Pick at least one date.")
        if not watch.get("sites"):
            return _fail("Pick at least one site.")
        if watch.get("theatre_mode") == "selected" and not watch.get("theatres"):
            return _fail("Select some theatres, or choose “Any theatre”.")
        old = self._store.get_watch(watch.get("id") or "")
        if old and old["movie"]["bms"]["code"] != watch["movie"]["bms"]["code"]:
            watch["movie"].pop("district", None)
        saved = self._store.save_watch({**watch, "active": True, "finished": False})
        self._watcher.check_now()
        return _ok(watch=self._summary(saved))

    @safe
    def delete_watch(self, watch_id: str):
        self._store.delete_watch(watch_id)
        return _ok()

    @safe
    def set_watch_active(self, watch_id: str, active: bool):
        w = self._store.get_watch(watch_id)
        if not w:
            return _fail("That watch no longer exists.")
        self._store.save_watch({**w, "active": bool(active)})
        if active:
            self._watcher.check_now()
        return _ok()

    @safe
    def watch_detail(self, watch_id: str):
        w = self._store.get_watch(watch_id)
        if not w:
            return _fail("That watch no longer exists.")
        snaps = self._store.snapshots_for(watch_id)
        status = self._store.data["status"].get(watch_id, {})
        favs = self._store.settings["favourites"].get(w["city"]["bms"], [])
        dates = []
        for date in w["dates"]:
            sites = []
            for site in w.get("sites", []):
                st = status.get(site, {}).get(date, {})
                raw = snaps.get(self._store.key(watch_id, site, date))
                theatres = []
                if raw:
                    snap = filter_snapshot(Snapshot.from_dict(raw), w, w["city"]["name"])
                    for t in snap.theatres:
                        theatres.append({
                            "name": t.name, "distance_km": t.distance_km,
                            "favourite": any(same_theatre(t.name, f, w["city"]["name"]) for f in favs),
                            "shows": [{"time": s.time, "start": s.start, "format": s.format, "screen": s.screen,
                                       "language": s.language, "availability": s.availability, "price": s.price}
                                      for s in sorted(t.shows, key=lambda s: s.start)],
                        })
                    theatres.sort(key=lambda t: (not t["favourite"], t["name"]))
                sites.append({"site": site, "site_name": SITE_NAMES[site], "status": st.get("status", "pending"),
                              "message": st.get("message", ""), "checked": st.get("at"),
                              "url": (raw or {}).get("url", ""), "theatres": theatres})
            dates.append({"date": date, "label": pretty_date(date), "sites": sites})
        return _ok(watch=self._summary(w), dates=dates)

    @safe
    def recommended_shows(self):
        return _ok(shows=recommended_shows(self._store.watches, self._store.data["snapshots"],
                                           self._store.settings["favourites"]))

    # ------------------------------------------------------------ alerts

    @safe
    def alerts(self):
        return _ok(alerts=self._store.alerts[:200])

    @safe
    def mark_read(self):
        self._store.mark_alerts_read()
        return _ok()

    @safe
    def clear_alerts(self):
        self._store.clear_alerts()
        return _ok()

    # ------------------------------------------------------------ settings & control

    @safe
    def save_settings(self, patch: dict):
        before = dict(self._store.settings)
        s = self._store.update_settings(patch)
        if "autostart" in patch:
            autostart.set_enabled(bool(s["autostart"]))
        if "interval_minutes" in patch and patch["interval_minutes"] != before.get("interval_minutes"):
            self._watcher.check_now()
        return _ok(settings=self._store.public_settings())

    @safe
    def test_channel(self, channel: str):
        return _ok(message=self._notifier.test(channel))

    @safe
    def check_now(self):
        self._watcher.check_now()
        return _ok()

    @safe
    def set_paused(self, paused: bool):
        self._store.update_settings({"paused": bool(paused)})
        self._watcher.check_now()
        return _ok()

    @safe
    def open_url(self, url: str):
        if url.startswith(("https://in.bookmyshow.com", "https://www.district.in", "https://ntfy.sh",
                           "https://t.me", "https://myaccount.google.com")):
            webbrowser.open(url)
            return _ok()
        return _fail("Only ticket-site links open from here.")

    @safe
    def now(self):
        return _ok(today=datetime.now().strftime("%Y%m%d"), ts=time.time())
