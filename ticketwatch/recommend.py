"""Recommended theatres, shows and movies, from what TicketWatch has seen."""

from __future__ import annotations

from datetime import datetime

from ticketwatch.matching import format_tags, premium_tags, same_theatre
from ticketwatch.models import ALMOST_FULL, AVAILABLE, FILLING, OPEN, SITE_NAMES, SOLD_OUT, UNKNOWN

_AVAIL_SCORE = {AVAILABLE: 3, FILLING: 2, ALMOST_FULL: 1, UNKNOWN: 1}
_AVAIL_TEXT = {AVAILABLE: "seats available", FILLING: "filling fast", ALMOST_FULL: "almost full", UNKNOWN: ""}


def area_of(name: str, city: str = "") -> str:
    """'PVR: Palazzo, The Nexus Vijaya Mall' -> 'Palazzo, The Nexus Vijaya Mall'; 'X, Kilpauk, Chennai' -> 'Kilpauk'."""
    if ":" in name:
        return name.split(":", 1)[1].strip()
    parts = [p.strip() for p in name.split(",")]
    parts = [p for p in parts if p.lower() != city.lower()]
    return parts[-1] if len(parts) > 1 else ""


def theatre_list(catalogue: list[dict], favourites: list[str], watches: list[dict], city: str) -> list[dict]:
    """The theatre picker's list: catalogue + favourites, with how often each was picked."""
    names = [c["name"] for c in catalogue]
    rows = [dict(c) for c in catalogue]
    for f in favourites:  # a favourite not seen on a page yet still shows
        if not any(same_theatre(f, n, city) for n in names):
            rows.append({"name": f, "ids": {}, "tags": format_tags(f), "distance_km": None})
    for r in rows:
        r["favourite"] = any(same_theatre(r["name"], f, city) for f in favourites)
        r["picks"] = sum(1 for w in watches if w.get("theatre_mode") == "selected"
                         and any(same_theatre(r["name"], n, city) for n in w.get("theatres") or []))
        r["area"] = area_of(r["name"], city)
        r["tags"] = [t for t in r.get("tags", []) if t not in ("2D", "3D")]
        r["sites"] = [SITE_NAMES[s] for s in r.get("ids", {}) if s in SITE_NAMES]
    rows.sort(key=lambda r: (not r["favourite"], -r["picks"], r["distance_km"] is None, r["distance_km"] or 0, r["name"]))
    return rows


def recommended_theatres(rows: list[dict], limit: int = 4) -> list[dict]:
    scored = []
    for r in rows:
        prem = premium_tags(r.get("tags", []))
        score = 2 * len(prem) + 2 * r.get("picks", 0) + (3 if r.get("favourite") else 0)
        if r.get("distance_km") is not None and r["distance_km"] <= 5:
            score += 1
        if score <= 0:
            continue
        why = []
        if prem:
            why.append(" · ".join(prem[:3]))
        if r.get("favourite"):
            why.append("favourite")
        if r.get("picks"):
            why.append(f"picked {r['picks']}×")
        if r.get("distance_km") is not None:
            why.append(f"{r['distance_km']:g} km")
        scored.append((score, {**r, "why": " · ".join(why)}))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:limit]]


def recommended_shows(watches: list[dict], snapshots: dict[str, dict], favourites: dict, limit: int = 6,
                      now: datetime | None = None) -> list[dict]:
    """Best bookable shows across active watches: premium screens, favourite theatres, evening, seats left."""
    now = now or datetime.now()
    by_id = {w["id"]: w for w in watches if w.get("active", True)}
    out = []
    for key, snap in snapshots.items():
        watch_id, site, date = key.split("|")
        w = by_id.get(watch_id)
        if not w or snap.get("status") != OPEN:
            continue
        city = w["city"]["name"]
        favs = favourites.get(w["city"]["bms"], [])
        chosen = w.get("theatres") if w.get("theatre_mode") == "selected" else []
        for t in snap.get("theatres", []):
            fav = any(same_theatre(t["name"], f, city) for f in favs)
            picked = any(same_theatre(t["name"], n, city) for n in chosen or [])
            for s in t.get("shows", []):
                if s["availability"] == SOLD_OUT or datetime.fromisoformat(s["start"]) <= now:
                    continue
                tags = format_tags(s.get("format", ""), s.get("screen", ""), t["name"])
                prem = premium_tags(tags)
                hour = int(s["start"][11:13])
                score = _AVAIL_SCORE.get(s["availability"], 0) + 2 * min(len(prem), 2) + (3 if fav else 0) \
                    + (2 if picked else 0) + (1.5 if 17 <= hour <= 21 else 0)
                why = [x for x in (" · ".join(prem[:2]), "favourite theatre" if fav else "",
                                   "evening" if 17 <= hour <= 21 else "", _AVAIL_TEXT.get(s["availability"], "")) if x]
                out.append((score, {
                    "movie": w["movie"]["title"], "theatre": t["name"], "date": date, "start": s["start"],
                    "format": s.get("screen") or s.get("format") or "", "availability": s["availability"],
                    "price": s.get("price"), "site": SITE_NAMES.get(site, site), "url": snap.get("url", ""),
                    "why": " · ".join(why) or "bookable now",
                }))
    out.sort(key=lambda x: (-x[0], x[1]["start"]))
    seen, picked_rows = set(), []
    for _, r in out:  # one per theatre+time across both sites
        k = (r["theatre"].split(",")[0].split(":")[0].lower(), r["start"])
        if k in seen:
            continue
        seen.add(k)
        picked_rows.append(r)
        if len(picked_rows) >= limit:
            break
    return picked_rows


def recommended_movies(movies: list[dict], watches: list[dict], limit: int = 10) -> list[dict]:
    """Upcoming first (that's when an alert helps), most liked first; skip ones already watched."""
    watched = {w["movie"].get("bms", {}).get("code") for w in watches} | {w["movie"]["title"].lower() for w in watches}
    seen, out = set(), []
    for m in sorted(movies, key=lambda m: (m.get("status") != "upcoming", -m.get("popularity", 0))):
        code = m.get("bms", {}).get("code")
        if code in watched or m["title"].lower() in watched or m["title"].lower() in seen:
            continue
        seen.add(m["title"].lower())
        out.append(m)
        if len(out) >= limit:
            break
    return out
