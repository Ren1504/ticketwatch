"""Store, recommendations, alert text and the watcher pipeline, with a fake browser."""

import json
from concurrent.futures import Future
from datetime import datetime

import pytest

from ticketwatch.api import Api
from ticketwatch.models import NOT_OPEN, OPEN, Show, Snapshot, Theatre
from ticketwatch.notify import Notifier, compose
from ticketwatch.recommend import area_of, recommended_movies, recommended_shows, recommended_theatres, theatre_list
from ticketwatch.store import Store
from ticketwatch.watcher import Watcher

DATE = "20991217"  # far future so the watcher never treats it as past


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def make_watch(store, **kw):
    w = {"movie": {"title": "Avengers: Doomsday", "bms": {"code": "ET00526306", "slug": "avengers-doomsday"}},
         "city": {"name": "Chennai", "bms": "chennai", "district": "chennai"}, "dates": [DATE], "sites": ["bms"],
         "theatre_mode": "any", "theatres": [], "formats": [], "languages": [], "times": []}
    w.update(kw)
    store.cache_put("bms-languages|ET00526306", ["english"])  # skip the movie-page lookup
    return store.save_watch(w)


def show(t, fmt="IMAX 3D", avail="available", day="2099-12-17"):
    return Show(start=f"{day}T{t}", format=fmt, availability=avail)


# ---------------------------------------------------------------- store

def test_settings_secrets_are_encrypted_and_kept(store, tmp_path):
    store.update_settings({"email": {"password": "hunter2", "to": "a@b.c"}})
    raw = json.loads((tmp_path / "settings.json").read_text())
    assert raw["email"]["password"] != "hunter2" and raw["email"]["password"].startswith("dpapi:")
    assert Store(tmp_path).settings["email"]["password"] == "hunter2"
    # Blank password from the UI keeps the saved one; the UI never sees it.
    store.update_settings({"email": {"password": "", "to": "x@y.z"}})
    assert store.settings["email"]["password"] == "hunter2"
    pub = store.public_settings()
    assert pub["email"]["password"] == "" and pub["email"]["password_set"] is True


def test_settings_merge_keeps_defaults(store):
    store.update_settings({"matrix": {"showtime": {"alarm": True}}})
    m = store.settings["matrix"]
    assert m["showtime"]["alarm"] is True and m["showtime"]["toast"] is True and m["open"]["email"] is True


def test_catalogue_merges_sites_by_name(store):
    store.add_to_catalogue("chennai", "bms", [{"name": "PVR: Sathyam, Royapettah", "id": "PVSR", "tags": ["Dolby"]}], "Chennai")
    store.add_to_catalogue("chennai", "district", [{"name": "PVR Sathyam, Royapettah, Chennai", "id": "1022244",
                                                    "distance_km": 4.2}], "Chennai")
    cat = store.catalogue("chennai")
    assert len(cat) == 1
    assert cat[0]["ids"] == {"bms": "PVSR", "district": "1022244"}
    assert cat[0]["distance_km"] == 4.2 and cat[0]["tags"] == ["Dolby"]


def test_broken_file_is_set_aside(tmp_path):
    (tmp_path / "watches.json").write_text("{not json")
    s = Store(tmp_path)
    assert s.watches == []
    assert list(tmp_path.glob("watches.broken-*.json"))


# ---------------------------------------------------------------- recommend

def test_area_of():
    assert area_of("PVR: Palazzo, The Nexus Vijaya Mall") == "Palazzo, The Nexus Vijaya Mall"
    assert area_of("Sangam Cinemas, Kilpauk, Chennai", "Chennai") == "Kilpauk"


def test_theatre_list_and_recommendations(store):
    cat = [{"name": "PVR: Palazzo", "ids": {"bms": "PVPZ"}, "tags": ["IMAX", "4DX"], "distance_km": None},
           {"name": "Kasi Talkies: Ashok Nagar", "ids": {"bms": "KASI"}, "tags": [], "distance_km": 9.0},
           {"name": "Sathyam Cinemas: Royapettah", "ids": {"bms": "SATH"}, "tags": ["Dolby"], "distance_km": 3.0}]
    watches = [{"theatre_mode": "selected", "theatres": ["Sathyam Cinemas, Royapettah"]}]
    rows = theatre_list(cat, ["Sathyam Cinemas: Royapettah", "Rohini Silver Screens: Koyambedu"], watches, "Chennai")
    assert rows[0]["name"] == "Sathyam Cinemas: Royapettah" and rows[0]["favourite"] and rows[0]["picks"] == 1
    assert any(r["name"].startswith("Rohini") for r in rows)  # unseen favourite still listed
    rec = recommended_theatres(rows)
    assert [r["name"] for r in rec][:2] == ["Sathyam Cinemas: Royapettah", "PVR: Palazzo"]
    assert "IMAX · 4DX" in rec[1]["why"]
    assert "Kasi Talkies: Ashok Nagar" not in [r["name"] for r in rec]


def test_recommended_shows_skips_sold_out_and_past():
    w = {"id": "w1", "active": True, "movie": {"title": "M"}, "city": {"name": "Chennai", "bms": "chennai"},
         "theatre_mode": "any", "theatres": []}
    snap = Snapshot("bms", DATE, OPEN, [
        Theatre("A", "PVR: Palazzo", [show("19:30", "IMAX 3D"), show("13:00", avail="sold_out")]),
        Theatre("B", "Kasi Talkies", [show("10:00", "2D", "filling")]),
    ], url="https://in.bookmyshow.com/x").to_dict()
    past = Snapshot("bms", "20000101", OPEN, [Theatre("C", "Old", [Show("2000-01-01T10:00")])]).to_dict()
    rows = recommended_shows([w], {f"w1|bms|{DATE}": snap, "w1|bms|20000101": past}, {}, now=datetime(2026, 12, 4))
    assert [(r["theatre"], r["start"][11:]) for r in rows] == [("PVR: Palazzo", "19:30"), ("Kasi Talkies", "10:00")]
    assert "IMAX" in rows[0]["why"] and "evening" in rows[0]["why"]


def test_recommended_movies_upcoming_first_and_unwatched():
    movies = [{"title": "Now A", "status": "now", "bms": {"code": "ET1"}},
              {"title": "Soon B", "status": "upcoming", "bms": {"code": "ET2"}},
              {"title": "Watched", "status": "upcoming", "bms": {"code": "ET3"}}]
    out = recommended_movies(movies, [{"movie": {"title": "Watched", "bms": {"code": "ET3"}}}])
    assert [m["title"] for m in out] == ["Soon B", "Now A"]


# ---------------------------------------------------------------- alert text

def test_compose_messages(store):
    w = make_watch(store)
    a = compose({"kind": "screen", "theatre": "Sathyam", "screen": "4DX 3D",
                 "shows": [{"time": "14:00", "format": "4DX 3D", "screen": ""}, {"time": "17:30", "format": "4DX 3D", "screen": ""}]},
                w, "bms", DATE, "https://in.bookmyshow.com/x")
    assert a["title"] == "Sathyam added a screen"
    assert a["body"].endswith("4DX 3D: 2:00 PM, 5:30 PM")
    assert a["times"] == ["14:00", "17:30"] and a["label"] == "New screen"
    o = compose({"kind": "open", "theatres": [{"theatre": f"T{i}"} for i in range(10)]}, w, "district", DATE, "")
    assert o["title"].startswith("Booking OPEN: Avengers: Doomsday") and "+2 more" in o["body"]


# ---------------------------------------------------------------- watcher pipeline

def test_watcher_languages_from_filter_then_cache(store):
    watcher = Watcher(store, FakeBrowser(), RecordingNotifier(store))
    assert watcher._languages(make_watch(store, languages=["Tamil"])) == ["tamil"]
    assert watcher._languages(make_watch(store)) == ["english"]

class FakeBrowser:
    def __init__(self):
        self.pages = []  # snapshots to return, in order
        self.error = None

    def submit(self, fn, priority=1):
        f = Future()
        f.set_result(self.pages.pop(0))
        return f


class RecordingNotifier(Notifier):
    def __init__(self, store):
        super().__init__(store)
        self.sent = []

    def send(self, channel, alert):
        self.sent.append((channel, alert["kind"], alert["title"]))
        return True


def test_watcher_end_to_end(store):
    w = make_watch(store, sites=["bms"])
    browser, notifier = FakeBrowser(), RecordingNotifier(store)
    watcher = Watcher(store, browser, notifier)
    pvr = Theatre("PVPZ", "PVR: Palazzo", [show("13:35"), show("17:05")])
    sath = Theatre("SATH", "Sathyam Cinemas", [show("10:00", "Dolby 2D")])
    pvr_more = Theatre("PVPZ", "PVR: Palazzo", [show("13:35"), show("17:05"), show("20:30"), show("14:00", "4DX 3D")])

    browser.pages = [Snapshot("bms", DATE, NOT_OPEN, url="u"),
                     Snapshot("bms", DATE, OPEN, [pvr], url="u"),
                     Snapshot("bms", DATE, OPEN, [pvr, sath], url="u"),
                     Snapshot("bms", DATE, OPEN, [pvr_more, sath], url="u")]
    assert watcher.check(w, "bms", DATE) == []                      # baseline: not open
    opened = watcher.check(w, "bms", DATE)
    assert [a["kind"] for a in opened] == ["open"]
    assert [a["kind"] for a in watcher.check(w, "bms", DATE)] == ["theatre"]
    assert sorted(a["kind"] for a in watcher.check(w, "bms", DATE)) == ["screen", "showtime"]

    # Default matrix: showtime goes to the toast only; the others ring the alarm too.
    # Push and email are switched off in this version even though the matrix still ticks them.
    kinds_by_channel = {}
    for ch, kind, _ in notifier.sent:
        kinds_by_channel.setdefault(kind, set()).add(ch)
    assert kinds_by_channel["open"] == {"alarm", "toast"}
    assert kinds_by_channel["showtime"] == {"toast"}
    assert len(store.alerts) == 4 and store.alerts[0]["sent"]
    assert store.data["status"][w["id"]]["bms"][DATE]["status"] == OPEN
    assert {c["name"] for c in store.catalogue("chennai")} == {"PVR: Palazzo", "Sathyam Cinemas"}


def test_same_news_from_second_site_is_not_repeated(store):
    w = make_watch(store, sites=["bms", "district"])
    browser, notifier = FakeBrowser(), RecordingNotifier(store)
    watcher = Watcher(store, browser, notifier)
    w = store.save_watch({**w, "movie": {**w["movie"], "district": {"slug": "avengers-doomsday", "id": "176735"}}})
    base = [Theatre("PVPZ", "PVR: Palazzo", [show("13:35")])]
    browser.pages = [Snapshot("bms", DATE, OPEN, base), Snapshot("district", DATE, OPEN,
                     [Theatre("1022274", "PVR Palazzo, Chennai", [show("13:35")])])]
    watcher.check(w, "bms", DATE)
    watcher.check(w, "district", DATE)
    new_b = Theatre("SATH", "Sathyam Cinemas: Royapettah", [show("10:00")])
    new_d = Theatre("1022244", "Sathyam Cinemas, Royapettah, Chennai", [show("10:00")])
    browser.pages = [Snapshot("bms", DATE, OPEN, base + [new_b]),
                     Snapshot("district", DATE, OPEN, [Theatre("1022274", "PVR Palazzo, Chennai", [show("13:35")]), new_d])]
    assert len(watcher.check(w, "bms", DATE)) == 1
    assert watcher.check(w, "district", DATE) == []  # BookMyShow already announced it


def test_api_validation_and_detail(store):
    class W:
        status = {}
        def check_now(self): pass
    api = Api(store, FakeBrowser(), W(), RecordingNotifier(store))
    assert api.save_watch({"movie": {}})["error"] == "Pick a movie first."
    w = make_watch(store)
    assert api.save_watch({**w, "theatre_mode": "selected", "theatres": []})["ok"] is False
    r = api.save_watch({**w, "dates": [DATE]})
    assert r["ok"] and r["watch"]["summary"]["label"] == "Waiting for first check"
    snap = Snapshot("bms", DATE, OPEN, [Theatre("PVPZ", "PVR: Palazzo", [show("13:35")])], url="u")
    store.put_check(store.key(w["id"], "bms", DATE), {}, snap.to_dict())
    store.set_status(w["id"], "bms", DATE, status=OPEN, theatres=1)
    d = api.watch_detail(w["id"])
    assert d["ok"] and d["dates"][0]["sites"][0]["theatres"][0]["shows"][0]["time"] == "13:35"
    assert api.refresh()["watches"][0]["summary"]["label"] == "Open · 1 theatre"
    assert api.open_url("file:///c:/windows")["ok"] is False


def test_stale_ui_cache_dropped_only_when_ui_changes(tmp_path, monkeypatch):
    from ticketwatch import app

    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("v1")
    monkeypatch.setattr(app, "UI_DIR", ui)
    storage = tmp_path / "webview"
    cache = storage / "EBWebView" / "Default" / "Cache"

    cache.mkdir(parents=True)
    app.drop_stale_ui_cache(storage)  # first start: no stamp yet
    assert not cache.exists()

    cache.mkdir(parents=True)
    app.drop_stale_ui_cache(storage)  # same UI: keep the cache
    assert cache.exists()

    (ui / "index.html").write_text("version 2")
    app.drop_stale_ui_cache(storage)  # UI updated: clear it
    assert not cache.exists()
