"""Plain data shapes shared by the site parsers, the diff logic and the UI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Seat availability, from most to least bookable.
AVAILABLE = "available"
FILLING = "filling"
ALMOST_FULL = "almost_full"
SOLD_OUT = "sold_out"
UNKNOWN = "unknown"

# Page status for one movie/date on one site.
OPEN = "open"
NOT_OPEN = "not_open"

# Alert kinds. Keys of the notification matrix in settings.
KIND_OPEN = "open"
KIND_THEATRE = "theatre"
KIND_SCREEN = "screen"
KIND_SHOWTIME = "showtime"
ALERT_KINDS = (KIND_OPEN, KIND_THEATRE, KIND_SCREEN, KIND_SHOWTIME)

SITE_NAMES = {"bms": "BookMyShow", "district": "District"}


@dataclass
class Show:
    start: str                 # "2026-12-17T13:35" (local time)
    format: str = ""           # e.g. "MS-Infinity Vsn 3d", "IMAX 2D"
    screen: str = ""           # screen label when the site gives one, e.g. "SANGAM 4K", "PXL"
    language: str = ""
    availability: str = UNKNOWN
    price: float | None = None
    session_id: str = ""

    @property
    def time(self) -> str:
        return self.start[11:16]

    @property
    def minutes(self) -> int:
        h, m = self.start[11:13], self.start[14:16]
        return int(h) * 60 + int(m)


@dataclass
class Theatre:
    id: str
    name: str
    shows: list[Show] = field(default_factory=list)
    distance_km: float | None = None
    url: str = ""


@dataclass
class Snapshot:
    site: str                  # "bms" | "district"
    date: str                  # "20261217"
    status: str                # OPEN | NOT_OPEN
    theatres: list[Theatre] = field(default_factory=list)
    url: str = ""
    runtime: int | None = None  # minutes, when the site says (District does)
    city_cinemas: list[dict] = field(default_factory=list)  # other cinemas in the city the page lists

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Snapshot":
        theatres = [
            Theatre(**{**t, "shows": [Show(**s) for s in t.get("shows", [])]})
            for t in d.get("theatres", [])
        ]
        return Snapshot(**{**d, "theatres": theatres})


class Blocked(Exception):
    """The site refused the request (403/429/challenge page). Retry later."""


class Unreadable(Exception):
    """The page loaded but its showtimes couldn't be parsed (site changed?)."""
