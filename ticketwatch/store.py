"""All saved data: settings, watches, alerts, watcher state and caches, as JSON files.

Every read/write goes through one lock; files are written atomically.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

from ticketwatch import secrets
from ticketwatch.matching import format_tags, same_theatre

CHANNELS = ("alarm", "toast", "push", "email")
SECRET_FIELDS = (("email", "password"), ("telegram", "bot_token"))
MAX_ALERTS = 500

DEFAULT_CITY = {"name": "Chennai", "bms": "chennai", "district": "chennai"}
DEFAULT_CITIES = [
    DEFAULT_CITY,
    {"name": "Bengaluru", "bms": "bengaluru", "district": "bengaluru"},
    {"name": "Mumbai", "bms": "mumbai", "district": "mumbai"},
    {"name": "Hyderabad", "bms": "hyderabad", "district": "hyderabad"},
    {"name": "Delhi NCR", "bms": "national-capital-region-ncr", "district": "delhi-ncr"},
    {"name": "Kolkata", "bms": "kolkata", "district": "kolkata"},
    {"name": "Pune", "bms": "pune", "district": "pune"},
    {"name": "Kochi", "bms": "kochi", "district": "kochi"},
    {"name": "Coimbatore", "bms": "coimbatore", "district": "coimbatore"},
    {"name": "Ahmedabad", "bms": "ahmedabad", "district": "ahmedabad"},
]

DEFAULT_SETTINGS = {
    "city": DEFAULT_CITY,
    "interval_minutes": 5,
    "paused": False,
    "matrix": {
        "open": {"alarm": True, "toast": True, "push": True, "email": True},
        "theatre": {"alarm": True, "toast": True, "push": True, "email": False},
        "screen": {"alarm": True, "toast": True, "push": True, "email": False},
        "showtime": {"alarm": False, "toast": True, "push": True, "email": False},
    },
    "alarm": {"display": "primary", "audio_device": "", "minutes": 5},
    "ntfy": {"topic": "", "server": "https://ntfy.sh"},
    "telegram": {"bot_token": "", "chat_id": ""},
    "email": {"to": "", "host": "smtp.gmail.com", "port": 587, "username": "", "password": ""},
    "autostart": True,
    "close_to_tray": True,
    "browser": {"channel": "msedge", "visible": False},
    "favourites": {},  # city bms slug -> [theatre names]
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


class Store:
    FILES = ("settings", "watches", "alerts", "state", "snapshots", "catalogue", "cache", "status")

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.data: dict = {}
        for name in self.FILES:
            self.data[name] = self._read(name)
        self.data["settings"] = _merge(DEFAULT_SETTINGS, self.data["settings"] or {})
        for section, field in SECRET_FIELDS:
            s = self.data["settings"][section]
            s[field] = secrets.unprotect(s.get(field, ""))
        for name, empty in (("watches", []), ("alerts", []), ("state", {}), ("snapshots", {}),
                            ("catalogue", {}), ("cache", {}), ("status", {})):
            if self.data[name] is None:
                self.data[name] = empty

    # ------------------------------------------------------------ files

    def _path(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def _read(self, name: str):
        p = self._path(name)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            p.replace(p.with_suffix(f".broken-{int(time.time())}.json"))  # keep it for inspection
            return None

    def save(self, *names: str) -> None:
        with self.lock:
            for name in names:
                data = self.data[name]
                if name == "settings":
                    data = copy.deepcopy(data)
                    for section, field in SECRET_FIELDS:
                        data[section][field] = secrets.protect(data[section].get(field, ""))
                tmp = self._path(name).with_suffix(".tmp")
                tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self._path(name))

    # ------------------------------------------------------------ settings

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def public_settings(self) -> dict:
        """Settings for the UI: secrets replaced by whether they're set."""
        with self.lock:
            s = copy.deepcopy(self.settings)
        for section, field in SECRET_FIELDS:
            s[section][f"{field}_set"] = bool(s[section][field])
            s[section][field] = ""
        return s

    def update_settings(self, patch: dict) -> dict:
        with self.lock:
            patch = copy.deepcopy(patch)
            for section, field in SECRET_FIELDS:
                sec = patch.get(section)
                if isinstance(sec, dict):
                    sec.pop(f"{field}_set", None)
                    if not sec.get(field) and not sec.get(f"clear_{field}"):
                        sec.pop(field, None)  # blank means "keep the saved one"
                    if sec.pop(f"clear_{field}", False):
                        sec[field] = ""
            self.data["settings"] = _merge(self.settings, patch)
            self.save("settings")
            return self.settings

    # ------------------------------------------------------------ watches

    @property
    def watches(self) -> list[dict]:
        return self.data["watches"]

    def get_watch(self, watch_id: str) -> dict | None:
        return next((w for w in self.watches if w["id"] == watch_id), None)

    def save_watch(self, watch: dict) -> dict:
        with self.lock:
            watch = copy.deepcopy(watch)
            if not watch.get("id"):
                watch["id"] = uuid.uuid4().hex[:12]
                watch["created"] = time.time()
                watch.setdefault("active", True)
            existing = self.get_watch(watch["id"])
            if existing:
                # Changing what's watched invalidates the saved baseline for removed dates/sites only.
                self.watches[self.watches.index(existing)] = {**existing, **watch}
            else:
                self.watches.append(watch)
            self.save("watches")
            return self.get_watch(watch["id"])

    def delete_watch(self, watch_id: str) -> None:
        with self.lock:
            self.data["watches"] = [w for w in self.watches if w["id"] != watch_id]
            for name in ("state", "snapshots", "status"):
                self.data[name] = {k: v for k, v in self.data[name].items() if not k.startswith(watch_id)}
            self.save("watches", "state", "snapshots", "status")

    # ------------------------------------------------------------ watcher state

    @staticmethod
    def key(watch_id: str, site: str, date: str) -> str:
        return f"{watch_id}|{site}|{date}"

    def get_state(self, key: str) -> dict | None:
        with self.lock:
            return copy.deepcopy(self.data["state"].get(key))

    def put_check(self, key: str, state: dict, snapshot: dict) -> None:
        with self.lock:
            self.data["state"][key] = state
            self.data["snapshots"][key] = snapshot
            self.save("state", "snapshots")

    def snapshots_for(self, watch_id: str) -> dict[str, dict]:
        with self.lock:
            return {k: v for k, v in self.data["snapshots"].items() if k.startswith(watch_id + "|")}

    def set_status(self, watch_id: str, site: str, date: str, **fields) -> None:
        with self.lock:
            st = self.data["status"].setdefault(watch_id, {})
            st.setdefault(site, {})[date] = {**st.get(site, {}).get(date, {}), **fields, "at": time.time()}
            self.save("status")

    # ------------------------------------------------------------ alerts

    @property
    def alerts(self) -> list[dict]:
        return self.data["alerts"]

    def add_alert(self, alert: dict) -> dict:
        with self.lock:
            alert = {"id": uuid.uuid4().hex[:12], "time": time.time(), "read": False, **alert}
            self.data["alerts"] = [alert] + self.alerts[: MAX_ALERTS - 1]
            self.save("alerts")
            return alert

    def recent_alert_like(self, watch_id: str, date: str, kind: str, theatre: str, times: list[str],
                          city: str, within: float = 6 * 3600) -> bool:
        """Was the same thing already announced (e.g. by the other site) recently?"""
        now = time.time()
        for a in self.alerts:
            if now - a["time"] > within:
                break
            if a.get("watch_id") != watch_id or a.get("date") != date or a.get("kind") != kind:
                continue
            if theatre and not same_theatre(theatre, a.get("theatre", ""), city):
                continue
            if times and not set(times) <= set(a.get("times", [])):
                continue
            return True
        return False

    def mark_alerts_read(self) -> None:
        with self.lock:
            for a in self.alerts:
                a["read"] = True
            self.save("alerts")

    def clear_alerts(self) -> None:
        with self.lock:
            self.data["alerts"] = []
            self.save("alerts")

    # ------------------------------------------------------------ theatre catalogue

    def add_to_catalogue(self, city_slug: str, site: str, theatres: list[dict], city_name: str = "") -> None:
        """Remember every theatre seen in a city, merged across sites by name."""
        with self.lock:
            cat = self.data["catalogue"].setdefault(city_slug, [])
            changed = False
            for t in theatres:
                entry = next((c for c in cat if same_theatre(c["name"], t["name"], city_name)), None)
                tags = sorted(set(t.get("tags") or []) | set(format_tags(t["name"])) - {"2D", "3D"})
                if entry is None:
                    entry = {"name": t["name"], "ids": {}, "tags": [], "distance_km": None}
                    cat.append(entry)
                    changed = True
                if entry["ids"].get(site) != t.get("id"):
                    entry["ids"][site] = t.get("id")
                    changed = True
                merged = sorted(set(entry["tags"]) | set(tags))
                if merged != entry["tags"]:
                    entry["tags"], changed = merged, True
                if t.get("distance_km") is not None and entry.get("distance_km") != t["distance_km"]:
                    entry["distance_km"], changed = t["distance_km"], True
            if changed:
                self.save("catalogue")

    def catalogue(self, city_slug: str) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self.data["catalogue"].get(city_slug, []))

    # ------------------------------------------------------------ cache

    def cache_get(self, key: str, max_age: float) -> object | None:
        with self.lock:
            hit = self.data["cache"].get(key)
            if hit and time.time() - hit["at"] < max_age:
                return copy.deepcopy(hit["value"])
            return None

    def cache_put(self, key: str, value) -> None:
        with self.lock:
            self.data["cache"][key] = {"at": time.time(), "value": value}
            self.save("cache")

    def cities(self) -> list[dict]:
        hit = self.cache_get("cities", 30 * 86400)
        return hit or DEFAULT_CITIES
