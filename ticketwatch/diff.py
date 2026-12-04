"""Turn the previous state and a fresh snapshot into alert events.

Kinds of event:
- open:     booking opened for this date (first time any shows appear)
- theatre:  a theatre that wasn't listed before now shows the movie
- screen:   a listed theatre runs the movie on another screen
- showtime: a listed theatre adds a show on a screen it already had

Sites rarely say which screen a show is on. A theatre's "screens" for the movie
are counted per screen label (when given) or format, and within that by how
many shows overlap in time: two shows 30 minutes apart can't be on one screen.

State is cumulative: theatres, screens and shows seen once are remembered, so
something that briefly disappears (sold out, site glitch) doesn't alert again.
"""

from __future__ import annotations

import heapq

from ticketwatch.matching import format_tags, in_time_window, norm, same_theatre
from ticketwatch.models import (
    KIND_OPEN, KIND_SCREEN, KIND_SHOWTIME, KIND_THEATRE, OPEN, Show, Snapshot, Theatre,
)

DEFAULT_RUNTIME = 150


# ---------------------------------------------------------------- filters

def filter_snapshot(snap: Snapshot, watch: dict, city: str = "") -> Snapshot:
    """Keep only the theatres and shows the watch asks for."""
    selected = watch.get("theatres") or []
    only_selected = watch.get("theatre_mode") == "selected" and selected
    formats = set(watch.get("formats") or [])
    languages = {l.lower() for l in watch.get("languages") or []}
    windows = watch.get("times") or []

    def show_ok(s: Show, t: Theatre) -> bool:
        if formats and not formats & set(format_tags(s.format, s.screen)):
            return False
        if languages and s.language and s.language.lower() not in languages:
            return False
        if windows and not any(in_time_window(s.minutes, w) for w in windows):
            return False
        return True

    out = []
    for t in snap.theatres:
        if only_selected and not any(same_theatre(t.name, n, city) for n in selected):
            continue
        shows = [s for s in t.shows if show_ok(s, t)]
        if shows or not (formats or languages or windows):
            out.append(Theatre(t.id, t.name, shows, t.distance_km, t.url))
    return Snapshot(snap.site, snap.date, snap.status, out, snap.url, snap.runtime)


# ---------------------------------------------------------------- screens

def show_key(s: Show) -> str:
    return f"{s.start}|{norm(s.format)}|{norm(s.screen)}"


def screen_group(s: Show) -> str:
    return norm(s.screen) or norm(s.format) or "standard"


def screen_units(t: Theatre, runtime: int) -> dict[str, list[Show]]:
    """{"<group>#<n>": shows} — one entry per screen the theatre seems to use.

    Shows are assigned greedily, earliest first, to the first free screen.
    """
    groups: dict[str, list[Show]] = {}
    for s in t.shows:
        groups.setdefault(screen_group(s), []).append(s)
    units: dict[str, list[Show]] = {}
    for g, shows in groups.items():
        free_at: list[tuple[int, int]] = []  # (end minute, screen number)
        count = 0
        for s in sorted(shows, key=lambda x: x.start):
            start = _abs_minutes(s)
            if free_at and free_at[0][0] <= start:
                _, n = heapq.heappop(free_at)
            else:
                count += 1
                n = count
            heapq.heappush(free_at, (start + runtime, n))
            units.setdefault(f"{g}#{n}", []).append(s)
    return units


def _abs_minutes(s: Show) -> int:
    # Day offset keeps after-midnight shows after the evening ones.
    return int(s.start[8:10]) * 24 * 60 + s.minutes


def estimate_runtime(snap: Snapshot) -> int:
    """Upper bound on the runtime from how closely one screen's shows follow each other.

    The smallest gap of 90+ minutes between shows of the same group is at least
    runtime + cleaning, so 90% of it is a safe guess. Never longer than the default.
    """
    if snap.runtime:
        return snap.runtime
    gaps = []
    for t in snap.theatres:
        groups: dict[str, list[int]] = {}
        for s in t.shows:
            groups.setdefault(screen_group(s), []).append(_abs_minutes(s))
        for starts in groups.values():
            starts.sort()
            gaps += [b - a for a, b in zip(starts, starts[1:]) if b - a >= 90]
    if not gaps:
        return DEFAULT_RUNTIME
    return max(90, min(DEFAULT_RUNTIME, int(min(gaps) * 0.9)))


def unit_label(unit: str, shows: list[Show]) -> str:
    s = shows[0]
    base = s.screen or s.format or "Standard screen"
    n = unit.rsplit("#", 1)[1]
    return base if n == "1" else f"{base} (screen {n})"


# ---------------------------------------------------------------- diff

def diff(prev: dict | None, snap: Snapshot, city: str = "") -> tuple[list[dict], dict]:
    """Compare a filtered snapshot with the saved state. Returns (events, new_state).

    The first call for a watch/site/date returns a single "baseline" event that
    should not ring: it only confirms the watch works.
    """
    if prev is None:
        state = _absorb(_empty_state(), snap)
        return [{"kind": "baseline", "status": snap.status, "theatres": _summaries(snap.theatres)}], state

    state = {**prev, "theatres": {k: dict(v) for k, v in prev.get("theatres", {}).items()}}
    if snap.status != OPEN:
        state["status"] = snap.status if not state.get("ever_open") else state["status"]
        return [], state

    if not state.get("ever_open"):
        state = _absorb(state, snap)
        return [{"kind": KIND_OPEN, "theatres": _summaries(snap.theatres)}], state

    runtime = state.get("runtime") or DEFAULT_RUNTIME
    events: list[dict] = []
    known = state["theatres"]
    for t in snap.theatres:
        key = _known_key(t, known, city)
        units = screen_units(t, runtime)
        if key is None:
            events.append({"kind": KIND_THEATRE, "theatre": t.name, "theatre_id": t.id,
                           "shows": _show_dicts(t.shows), "screens": len(units)})
            continue
        seen = known[key]
        new_units = sorted(u for u in units if u not in seen["units"])
        claimed: set[str] = set()
        # One event per screen group that gained a screen. Which show "is" on the new screen is a
        # guess (greedy assignment), so the news is the group's new shows, wherever they landed.
        for group in dict.fromkeys(u.rsplit("#", 1)[0] for u in new_units):
            last = [u for u in new_units if u.rsplit("#", 1)[0] == group][-1]
            group_shows = [s for u, ss in units.items() if u.rsplit("#", 1)[0] == group for s in ss]
            fresh = [s for s in group_shows if show_key(s) not in seen["shows"]] or units[last]
            claimed |= {show_key(s) for s in fresh}
            events.append({"kind": KIND_SCREEN, "theatre": t.name, "theatre_id": t.id,
                           "screen": unit_label(last, units[last]), "shows": _show_dicts(fresh)})
        new_shows = [s for s in t.shows if show_key(s) not in seen["shows"] and show_key(s) not in claimed]
        if new_shows:
            events.append({"kind": KIND_SHOWTIME, "theatre": t.name, "theatre_id": t.id,
                           "shows": _show_dicts(new_shows)})
    return events, _absorb(state, snap)


def _empty_state() -> dict:
    return {"status": None, "ever_open": False, "runtime": None, "theatres": {}}


def _known_key(t: Theatre, known: dict, city: str) -> str | None:
    if t.id in known:
        return t.id
    for k, v in known.items():
        if same_theatre(t.name, v["name"], city):
            return k
    return None


def _absorb(state: dict, snap: Snapshot) -> dict:
    """Merge everything in the snapshot into the cumulative state."""
    state = {**state, "theatres": dict(state.get("theatres", {}))}
    if snap.status == OPEN and snap.theatres:
        if not state.get("runtime"):
            state["runtime"] = estimate_runtime(snap)  # frozen once set, so counts stay comparable
        state["ever_open"] = True
        state["status"] = OPEN
    elif not state.get("ever_open"):
        state["status"] = snap.status
    runtime = state.get("runtime") or DEFAULT_RUNTIME
    for t in snap.theatres:
        key = _known_key(t, state["theatres"], "") or t.id
        old = state["theatres"].get(key, {"name": t.name, "shows": [], "units": []})
        shows = set(old["shows"]) | {show_key(s) for s in t.shows}
        units = set(old["units"]) | set(screen_units(t, runtime))
        state["theatres"][key] = {"name": old["name"], "shows": sorted(shows), "units": sorted(units)}
    return state


def _show_dicts(shows: list[Show]) -> list[dict]:
    return [{"time": s.time, "start": s.start, "format": s.format, "screen": s.screen,
             "availability": s.availability, "language": s.language} for s in sorted(shows, key=lambda x: x.start)]


def _summaries(theatres: list[Theatre]) -> list[dict]:
    return [{"theatre": t.name, "theatre_id": t.id, "shows": _show_dicts(t.shows)} for t in theatres]
