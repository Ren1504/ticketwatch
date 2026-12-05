"""BookMyShow (in.bookmyshow.com).

The showtimes page embeds its data as JSON in `window.__INITIAL_STATE__`: one
"venue-card" per theatre, each with "showtimesSections" (one per language +
format, e.g. "English MS-Infinity Vsn 3d") holding the shows. Footer/SEO lists
of cinemas NOT showing the film are ignored.

Movie lists come from the explore pages' own API calls
(/api/explore/v1/discover/movies-<city>, .../upcoming-movies-<city>).
"""

from __future__ import annotations

import json
import random
import re

from ticketwatch.models import (
    ALMOST_FULL, AVAILABLE, FILLING, NOT_OPEN, OPEN, SOLD_OUT, UNKNOWN, Show, Snapshot, Theatre, Unreadable,
)
from ticketwatch.sites.common import merge_theatres, load

KEY = "bms"
BASE = "https://in.bookmyshow.com"
LANGUAGES = {
    "english", "tamil", "hindi", "telugu", "malayalam", "kannada", "bengali", "marathi",
    "gujarati", "punjabi", "odia", "japanese", "korean", "spanish", "french", "assamese",
}
DATE_RE = re.compile(r"/(\d{8})/?$")
MOVIE_URL_RE = re.compile(r"bookmyshow\.com/movies/(?:([a-z0-9-]+)/)?([a-z0-9-]+)/(?:buytickets/)?(ET\d{8})", re.I)


# ---------------------------------------------------------------- urls

def buytickets_url(movie: dict, city_slug: str, date: str, language: str = "") -> str:
    """Showtimes page. With a language, it covers every version (2D, 3D, IMAX...) in that language;
    without one, BookMyShow shows only the single version the event code names."""
    b = movie["bms"]
    url = f"{BASE}/movies/{city_slug}/{b['slug']}/buytickets/{b['code']}/{date}"
    if language:
        url += f"?etCodes=*&language={language.lower()}&refEventCode={b['code']}"
    return url


def movie_page_url(movie: dict, city_slug: str) -> str:
    b = movie["bms"]
    return f"{BASE}/movies/{city_slug}/{b['slug']}/{b['code']}"


def page_date(url: str) -> str | None:
    m = DATE_RE.search(url.split("?")[0].split("#")[0].rstrip("/"))
    return m.group(1) if m else None


def movie_from_url(url: str) -> dict | None:
    """A movie record from a pasted BookMyShow movie or showtimes link."""
    m = MOVIE_URL_RE.search(url)
    if not m:
        return None
    slug, code = m.group(2), m.group(3).upper()
    title = slug.replace("-", " ").title()
    return {"title": title, "language": "", "poster": "", "status": "", "genre": "",
            "bms": {"code": code, "slug": slug, "url": f"{BASE}/movies/{m.group(1) or 'india'}/{slug}/{code}"}}


# ---------------------------------------------------------------- parsing

def parse_initial_state(html: str) -> dict | None:
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html)
    if not m:
        return None
    try:
        state, _ = json.JSONDecoder().raw_decode(html, m.end())
        return state
    except json.JSONDecodeError:
        return None


def _walk(obj, out: list, pred):
    if isinstance(obj, dict):
        if pred(obj):
            out.append(obj)
            return
        for v in obj.values():
            _walk(v, out, pred)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, out, pred)


def _availability(style_id: str, avail_status: str) -> str:
    s = (style_id or "").lower()
    if "green" in s:
        return AVAILABLE
    if "yellow" in s or "orange" in s:
        return FILLING
    if "red" in s:
        return ALMOST_FULL
    if "grey" in s or "gray" in s or avail_status == "0":
        return SOLD_OUT
    return UNKNOWN


def _split_section(title: str) -> tuple[str, str]:
    """'English MS-Infinity Vsn 3d' -> ('English', 'MS-Infinity Vsn 3d')."""
    first, _, rest = title.strip().partition(" ")
    if first.lower() in LANGUAGES:
        return first.title(), rest.strip()
    return "", title.strip()


def _min_price(show: dict) -> float | None:
    prices = []
    widgets = (((show.get("customGestureCTA") or {}).get("additionalData") or {})
               .get("bottomSheetData") or {}).get("widgets") or []
    for w in widgets:
        cost = (w.get("variableData") or {}).get("seatCost")
        if cost:
            m = re.search(r"[\d,]+(?:\.\d+)?", cost)
            if m:
                prices.append(float(m.group(0).replace(",", "")))
    return min(prices) if prices else None


def _widget_format(show: dict) -> str:
    """'English • MS-Infinity Vsn 3d' from the show's info sheet (pages without section titles)."""
    widgets = (((show.get("customGestureCTA") or {}).get("additionalData") or {})
               .get("bottomSheetData") or {}).get("widgets") or []
    for w in widgets:
        fmt = (w.get("variableData") or {}).get("format")
        if fmt:
            return fmt
    return ""


def _split_format(text: str) -> tuple[str, str]:
    """'English • MS-Infinity Vsn 3d | BIGPIX' or 'English MS-Infinity Vsn 3d' -> (language, format).

    The screen after '|' is dropped: it's in screenAttr, and keeping it would make the same show
    look different depending on which page layout BookMyShow served.
    """
    text = text.split(" | ")[0]
    if "•" in text:
        lang, _, fmt = text.partition("•")
        if lang.strip().lower() in LANGUAGES:
            return lang.strip().title(), fmt.strip()
    return _split_section(text)


def _iso(dt: str) -> str:
    # "202612171335" -> "2026-12-17T13:35"
    return f"{dt[0:4]}-{dt[4:6]}-{dt[6:8]}T{dt[8:10]}:{dt[10:12]}"


def parse_showtimes(html: str) -> list[Theatre] | None:
    """Theatres and shows on a buytickets page. None if the page data isn't there at all."""
    state = parse_initial_state(html)
    if state is None:
        return None
    cards: list[dict] = []
    _walk(state, cards, lambda o: o.get("type") == "venue-card" and isinstance(o.get("additionalData"), dict))
    theatres: dict[str, Theatre] = {}
    for card in cards:
        ad = card["additionalData"]
        code, name = ad.get("venueCode"), (ad.get("venueName") or "").strip()
        if not code or not name:
            continue
        t = theatres.setdefault(code, Theatre(id=code, name=name))
        for section in card.get("showtimesSections") or []:
            title = " ".join(c.get("text", "") for part in section.get("text") or []
                             for c in part.get("components") or [] if c.get("text"))
            for st in section.get("showtimes") or []:
                sd = st.get("additionalData") or {}
                if not sd.get("showDateTime"):
                    continue
                language, fmt = _split_format(title or _widget_format(st))
                t.shows.append(Show(
                    start=_iso(sd["showDateTime"]), format=fmt, screen=st.get("screenAttr") or "",
                    language=language, availability=_availability(st.get("styleId"), sd.get("availStatus")),
                    price=_min_price(st), session_id=str(sd.get("sessionId") or ""),
                ))
    return list(theatres.values())


def parse_movie_languages(html: str) -> list[str]:
    """Languages the movie page offers, e.g. ['english', 'hindi', 'tamil']."""
    out: list[str] = []
    for block in re.findall(r'"languages"\s*:\s*(\[[^\]]*\])', html):
        try:
            items = json.loads(block)
        except json.JSONDecodeError:
            continue
        for it in items:
            name = (it.get("description") or it.get("label") or "") if isinstance(it, dict) else str(it)
            if name.lower() in LANGUAGES and name.lower() not in out:
                out.append(name.lower())
    return out


def parse_top_cinemas(html: str) -> list[dict]:
    """The 'Top Cinemas in <city>' footer list: cinemas in the city, showing this film or not."""
    state = parse_initial_state(html) or {}
    blocks: list[dict] = []
    _walk(state, blocks, lambda o: str(o.get("heading", "")).startswith("Top Cinemas in"))
    out = []
    for b in blocks:
        for it in b.get("items") or []:
            m = re.search(r"/cinemas/[^/]+/[^/]+/([A-Z0-9]+)", it.get("link", ""))
            if m and it.get("label"):
                out.append({"id": m.group(1), "name": it["label"].strip()})
    return out


RATING_RE = re.compile(r"^(U|UA|A|S|UA\d+\+?|U/A)$", re.I)


def parse_likes(text: str) -> int:
    """'21K+ Likes' -> 21000, '490+ Likes' -> 490."""
    m = re.search(r"([\d.]+)\s*([KM]?)", text or "", re.I)
    if not m:
        return 0
    return int(float(m.group(1)) * {"": 1, "K": 1_000, "M": 1_000_000}[m.group(2).upper()])


def parse_movie_list(data: dict, status: str) -> list[dict]:
    """Movies from a discover API response.

    Card lines vary: now showing has [title, rating, languages]; upcoming has
    [title, genres, likes]. Each line is classified by what it looks like.
    """
    movies = []
    for listing in data.get("listings") or []:
        for card in listing.get("cards") or []:
            m = MOVIE_URL_RE.search(card.get("ctaUrl") or "")
            if not m:
                continue
            texts = [" ".join(c.get("text", "") for c in t.get("components") or []).strip() for t in card.get("text") or []]
            analytics = card.get("analytics") or {}
            info = {"rating": "", "language": "", "genre": "", "likes": ""}
            for t in texts[1:]:
                if "like" in t.lower():
                    info["likes"] = t
                elif RATING_RE.match(t):
                    info["rating"] = t
                elif all(w.strip().lower() in LANGUAGES for w in t.split(",") if w.strip()):
                    info["language"] = t
                elif t:
                    info["genre"] = t.replace("/", ", ")
            info["language"] = info["language"] or (analytics.get("language") or "").title()
            info["genre"] = info["genre"] or (analytics.get("genre") or "").replace("|", ", ").title()
            movies.append({
                "title": texts[0] if texts else m.group(2).replace("-", " ").title(),
                **info, "popularity": parse_likes(info["likes"]),
                "poster": (card.get("image") or {}).get("url", ""),
                "status": status,
                "bms": {"code": m.group(3).upper(), "slug": m.group(2), "url": card["ctaUrl"]},
            })
    return movies


def parse_regions(data: dict) -> list[dict]:
    """Cities from the regions API: [{name, bms, district}]."""
    out, seen = [], set()
    for group in ("TopCities", "OtherCities"):
        for r in (data.get("BookMyShow") or {}).get(group) or []:
            slug = r.get("RegionSlug")
            if slug and slug not in seen:
                seen.add(slug)
                out.append({"name": r.get("RegionName", slug.title()), "bms": slug, "district": slug,
                            "top": group == "TopCities"})
    return out


# ---------------------------------------------------------------- browser

def fetch_languages(page, movie: dict, city_slug: str) -> list[str]:
    load(page, movie_page_url(movie, city_slug), settle_ms=1000)
    return parse_movie_languages(page.content())


def _check_one(page, url: str, date: str) -> tuple[str, list[Theatre], list[dict]]:
    load(page, url)
    final = page.url
    # Before booking opens, BMS redirects to another date or away from buytickets.
    if "/buytickets/" not in final or (page_date(final) and page_date(final) != date):
        return NOT_OPEN, [], []
    html = page.content()
    theatres = parse_showtimes(html)
    if not theatres:
        main_text = ""
        try:
            main_text = page.inner_text("main", timeout=3_000).lower()
        except Exception:
            pass
        if theatres is not None or "no shows" in main_text or "couldn't find" in main_text:
            return NOT_OPEN, [], parse_top_cinemas(html)
        raise Unreadable("BookMyShow page loaded but its showtimes couldn't be read")
    return OPEN, theatres, parse_top_cinemas(html)


def check(page, movie: dict, city: dict, date: str, languages: list[str] | None = None) -> Snapshot:
    """Load the showtimes for one date, once per language, and merge. Raises Blocked / Unreadable."""
    if languages is None:
        languages = movie.get("languages") or fetch_languages(page, movie, city["bms"])
    urls = [buytickets_url(movie, city["bms"], date, lang) for lang in languages] or         [buytickets_url(movie, city["bms"], date)]
    groups, cinemas, open_url = [], [], ""
    for i, url in enumerate(urls):
        if i:
            page.wait_for_timeout(random.randint(2000, 4000))  # be gentle between languages
        status, theatres, top = _check_one(page, url, date)
        cinemas = cinemas or top
        if status == OPEN:
            groups.append(theatres)
            open_url = open_url or url
    if not groups:
        return Snapshot(KEY, date, NOT_OPEN, url=urls[0], city_cinemas=cinemas)
    return Snapshot(KEY, date, OPEN, merge_theatres(groups), url=open_url, city_cinemas=cinemas)


def embedded_discovery(html: str, pathname: str) -> dict | None:
    """The discover API data that BookMyShow now renders into the page's __INITIAL_STATE__."""
    key = f'"getDiscoveryData-{pathname}-"'
    dec, pos = json.JSONDecoder(), 0
    while (i := html.find(key, pos)) >= 0:
        pos = i + 1
        start = html.find("{", i + len(key))
        if start < 0 or html[i + len(key):start].strip() != ":":
            continue
        try:
            data = dec.raw_decode(html, start)[0].get("data")
        except (ValueError, AttributeError):
            continue
        if isinstance(data, dict) and data.get("listings"):
            return data
    return None


def _load_watching(page, url: str, marker: str) -> dict | None:
    """Load a page and return the JSON of the first OK response whose URL has `marker`, if one came."""
    got = []

    def on_response(r):
        if not got and marker in r.url and r.status == 200:
            got.append(r)

    page.on("response", on_response)
    try:
        load(page, url, settle_ms=500)
    finally:
        page.remove_listener("response", on_response)
    try:
        return got[0].json() if got else None
    except Exception:
        return None


def _fetch_json(page, path: str) -> dict | None:
    """Fetch a same-site API path from inside the page (it carries the site's cookies)."""
    try:
        return page.evaluate("""async p => { const r = await fetch(p, { credentials: 'include' });
            return r.ok ? r.json() : null; }""", path)
    except Exception:
        return None


def discover(page, city_slug: str) -> dict:
    """Now-showing and upcoming movies, plus the city list, for one city.

    The list used to come from a discover API call the page made; now the server usually renders it
    into the page itself, so take whichever is there.
    """
    result = {"movies": [], "cities": []}
    for path, status in ((f"explore/movies-{city_slug}", "now"), (f"explore/upcoming-movies-{city_slug}", "upcoming")):
        data = _load_watching(page, f"{BASE}/{path}", f"/discover/{path.split('/')[1]}")
        if not data:
            data = embedded_discovery(page.content(), f"/{path}")
        if not data and status == "now":
            raise Unreadable("BookMyShow's movie list couldn't be read")
        try:
            result["movies"] += parse_movie_list(data or {}, status)
        except Exception:
            pass
    return result


def fetch_cities(page) -> list[dict]:
    data = _load_watching(page, f"{BASE}/explore/home", "/discover/regions")
    if not data:
        data = _fetch_json(page, "/api/explore/v1/discover/regions")
    if not data:
        raise Unreadable("BookMyShow's city list couldn't be read")
    return parse_regions(data)
