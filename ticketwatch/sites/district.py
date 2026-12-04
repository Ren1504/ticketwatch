"""District by Zomato (www.district.in).

The showtimes page renders one `li.*__movieSessions` per cinema with a
`li.*__timeblock` per show: time, optional screen label ("SANGAM 4K"), format
("MS INFINITY VISION 3D") and a colour class for availability. It also embeds
schema.org ScreeningEvent JSON-LD (capped at ~50 shows) with start/end times,
which gives the runtime and confirms which date the page is showing.
"""

from __future__ import annotations

import json
import random
import re
from datetime import date as Date, datetime, timedelta

from ticketwatch.matching import slugify
from ticketwatch.models import (
    ALMOST_FULL, AVAILABLE, FILLING, NOT_OPEN, OPEN, SOLD_OUT, UNKNOWN, Show, Snapshot, Theatre, Unreadable,
)
from ticketwatch.sites.common import load, merge_theatres, parse_html

KEY = "district"
BASE = "https://www.district.in"
MOVIE_LINK_RE = re.compile(r"/movies/([a-z0-9-]+?)-movie-tickets(?:-in-([a-z0-9-]+))?-MV(\d+)")


def showtimes_url(movie: dict, city_slug: str, date: str, fmt_group: str = "") -> str:
    """`fmt_group` picks the language (District shows one language per page)."""
    d = movie["district"]
    iso = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    q = f"frmtid={fmt_group}&fromdate={iso}" if fmt_group else f"fromdate={iso}"
    return f"{BASE}/movies/{d['slug']}-movie-tickets-in-{city_slug}-MV{d['id']}?{q}"


def parse_language_groups(html: str) -> list[tuple[str, str]]:
    """[('English', 'Mm5dpqTqJz'), ('Tamil', 'chjP5dFQh1')] from the page's languageFormatGroups."""
    i = html.find('"languageFormatGroups"')
    if i < 0:
        return []
    try:
        groups, _ = json.JSONDecoder().raw_decode(html, html.index("[", i))
    except (ValueError, json.JSONDecodeError):
        return []
    out = []
    for g in groups if isinstance(groups, list) else []:
        lang, fid = g.get("language") or g.get("lang"), g.get("fmtGrpId") or g.get("format")
        if lang and fid and (lang, fid) not in out:
            out.append((lang, fid))
    return out


# ---------------------------------------------------------------- parsing

def parse_ld_events(html: str) -> list[dict]:
    events = []
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        events += [i for i in items if isinstance(i, dict) and i.get("@type") == "ScreeningEvent"]
    return events


def runtime_from_ld(events: list[dict]) -> int | None:
    for e in events:
        try:
            a = datetime.fromisoformat(e["startDate"])
            b = datetime.fromisoformat(e["endDate"])
        except (KeyError, ValueError):
            continue
        minutes = int((b - a).total_seconds() // 60)
        if 60 <= minutes <= 300:
            return minutes
    return None


def _availability(cls: str) -> str:
    c = cls.lower()
    if "greencol" in c:
        return AVAILABLE
    if "yellowcol" in c or "orangecol" in c:
        return FILLING
    if "redcol" in c:
        return ALMOST_FULL
    if "greycol" in c or "graycol" in c:
        return SOLD_OUT
    return UNKNOWN


def _to_24h(t: str) -> str | None:
    m = re.match(r"(\d{1,2}):(\d{2})\s*([AP]M)", t.strip(), re.I)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), m.group(2), m.group(3).upper()
    h = (h % 12) + (12 if ap == "PM" else 0)
    return f"{h:02d}:{mi}"


def parse_showtimes(html: str, date: str) -> list[Theatre]:
    root = parse_html(html)
    iso = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    next_day = None
    theatres = []
    for block in root.find_all(lambda n: n.tag == "li" and n.has_class("__movieSessions")):
        link = block.find(lambda n: n.tag == "a" and re.search(r"-CD\d+", n.attrs.get("href", "")) and n.text())
        if not link:
            continue
        cid = re.search(r"-CD(\d+)", link.attrs["href"]).group(1)
        dist = block.find(lambda n: n.has_class("__distanceCta"))
        km = None
        if dist:
            m = re.search(r"([\d.]+)\s*km", dist.text())
            km = float(m.group(1)) if m else None
        t = Theatre(id=cid, name=link.text(), distance_km=km, url=BASE + link.attrs["href"])
        last_minutes = -1
        for tb in block.find_all(lambda n: n.tag == "li" and n.has_class("__timeblock")):
            time_div = tb.find(lambda n: n.tag == "div" and n.has_class("__time"))
            if not time_div:
                continue
            hhmm = _to_24h(time_div.own_text())
            if not hhmm:
                continue
            minutes = int(hhmm[:2]) * 60 + int(hhmm[3:])
            day = iso
            if minutes < last_minutes:  # list wrapped past midnight
                next_day = next_day or _next_day(iso)
                day = next_day
            last_minutes = max(last_minutes, minutes)
            screen = tb.find(lambda n: n.has_class("__timeblock__frmt"))
            fmt = tb.find(lambda n: n.has_class("__premiumLabel"))
            t.shows.append(Show(
                start=f"{day}T{hhmm}", format=fmt.text() if fmt else "",
                screen=screen.text() if screen else "", availability=_availability(time_div.cls),
            ))
        theatres.append(t)
    return theatres


def _next_day(iso: str) -> str:
    return (Date.fromisoformat(iso) + timedelta(days=1)).isoformat()


def page_shows_date(events: list[dict], date: str) -> bool | None:
    """Whether the JSON-LD shows are for `date`. None if there's no JSON-LD to tell."""
    if not events:
        return None
    iso = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    return any(str(e.get("startDate", "")).startswith(iso) for e in events)


def parse_movie_links(html: str, city_slug: str) -> dict[str, dict]:
    """{movie slug: {"slug", "id"}} for movies the page links to in this city (or nationally)."""
    out: dict[str, dict] = {}
    for slug, city, mv in MOVIE_LINK_RE.findall(html):
        if city and city != city_slug:
            continue
        out.setdefault(slug, {"slug": slug, "id": mv})
    return out


def match_movie(title: str, links: dict[str, dict]) -> dict | None:
    s = slugify(title)
    if s in links:
        return links[s]
    # Allow small differences, e.g. a missing subtitle after a colon.
    for slug, d in links.items():
        if slug.startswith(s + "-") or s.startswith(slug + "-"):
            return d
    return None


# ---------------------------------------------------------------- browser

def find_movie(page, title: str, city_slug: str) -> dict | None:
    """District's id for a movie, found from its movies page. None if not listed yet."""
    load(page, f"{BASE}/movies/", settle_ms=1000)
    return match_movie(title, parse_movie_links(page.content(), city_slug))


def _read(page, movie: dict, url: str, date: str) -> tuple[list[Theatre] | None, list[dict], str]:
    """Load one showtimes page -> (theatres or None if not on sale, JSON-LD events, html)."""
    load(page, url)
    html = page.content()
    events = parse_ld_events(html)
    theatres = parse_showtimes(html, date)
    on_date = page_shows_date(events, date)
    if on_date is False or not theatres:
        if on_date is None and not theatres and "movieSessions" not in html and "no shows" not in html.lower():
            # No JSON-LD, no sessions and no "no shows" message: probably a page change.
            if "MV" + movie["district"]["id"] not in page.url:
                raise Unreadable("District page didn't load the movie")
        return None, events, html
    return theatres, events, html


def check(page, movie: dict, city: dict, date: str, languages: list[str] | None = None) -> Snapshot:
    """District shows one language per page: load the default one, then each other wanted language."""
    url = showtimes_url(movie, city["district"], date)
    theatres, events, html = _read(page, movie, url, date)
    groups = parse_language_groups(html)
    wanted = [(l, f) for l, f in groups if not languages or l.lower() in languages]
    if len(groups) <= 1 or not wanted:
        if theatres is None:
            return Snapshot(KEY, date, NOT_OPEN, url=url)
        if len(groups) == 1:
            for t in theatres:
                for s in t.shows:
                    s.language = s.language or groups[0][0]
        return Snapshot(KEY, date, OPEN, theatres, url=url, runtime=runtime_from_ld(events))
    found, runtime, open_url = [], None, ""
    for lang, fid in wanted:
        page.wait_for_timeout(random.randint(2000, 4000))  # be gentle between languages
        lurl = showtimes_url(movie, city["district"], date, fid)
        got, ev, _ = _read(page, movie, lurl, date)
        if got is None:
            continue
        for t in got:
            for s in t.shows:
                s.language = s.language or lang
        found.append(got)
        runtime = runtime or runtime_from_ld(ev)
        open_url = open_url or lurl
    if not found:
        return Snapshot(KEY, date, NOT_OPEN, url=url)
    return Snapshot(KEY, date, OPEN, merge_theatres(found), url=open_url, runtime=runtime or runtime_from_ld(events))
