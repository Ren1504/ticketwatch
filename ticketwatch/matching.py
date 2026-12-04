"""Name matching and format tagging.

BookMyShow and District name the same cinema differently
("PVR: Sathyam, Royapettah" vs "PVR Sathyam, Royapettah, Chennai"), so theatres
are compared by their significant words, not by exact text.
"""

from __future__ import annotations

import re
import unicodedata

_STOP = {
    "cinema", "cinemas", "theatre", "theatres", "theater", "theaters", "the", "and",
    "multiplex", "cineplex", "screens", "screen", "formerly", "a", "of", "at",
}


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def name_tokens(name: str, city: str = "") -> frozenset[str]:
    """Significant words of a theatre name: no brackets, punctuation, filler or city."""
    name = re.sub(r"\([^)]*\)", " ", name.lower())
    words = re.split(r"[^a-z0-9]+", name)
    drop = _STOP | set(re.split(r"[^a-z0-9]+", city.lower()))
    return frozenset(w for w in words if w and w not in drop)


def same_theatre(a: str, b: str, city: str = "") -> bool:
    ta, tb = name_tokens(a, city), name_tokens(b, city)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    common = len(ta & tb)
    return common >= 2 and common / min(len(ta), len(tb)) >= 0.75


def find_theatre(name: str, candidates: list[str], city: str = "") -> str | None:
    for c in candidates:
        if same_theatre(name, c, city):
            return c
    return None


# ---------------------------------------------------------------- formats

PREMIUM = ("IMAX", "4DX", "ScreenX", "PXL", "ICE", "MX4D", "Laser", "Dolby")
FORMAT_CHOICES = ("IMAX", "4DX", "ScreenX", "PXL", "Laser", "Dolby", "3D", "2D")

_FORMAT_RULES = (
    ("IMAX", r"imax"),
    ("4DX", r"4dx"),
    ("ScreenX", r"screen ?x"),
    ("PXL", r"\bp ?\[?xl\]?\b"),
    ("ICE", r"\bice\b"),
    ("MX4D", r"mx4d"),
    ("Laser", r"laser"),
    ("Dolby", r"dolby|atmos"),
)


def format_tags(*texts: str) -> list[str]:
    """Tags like IMAX / 4DX / Dolby / 3D / 2D from format, screen or theatre text."""
    t = " ".join(x for x in texts if x).lower()
    tags = [tag for tag, rx in _FORMAT_RULES if re.search(rx, t)]
    tags.append("3D" if re.search(r"\b3d\b", t) else "2D")
    return tags


def premium_tags(tags: list[str]) -> list[str]:
    return [t for t in tags if t in PREMIUM]


# ---------------------------------------------------------------- show times

TIME_WINDOWS = {
    "Morning": (5 * 60, 12 * 60),
    "Afternoon": (12 * 60, 16 * 60),
    "Evening": (16 * 60, 20 * 60),
    "Late night": (20 * 60, 29 * 60),  # through 5 AM
}


def in_time_window(minutes: int, window: str) -> bool:
    lo, hi = TIME_WINDOWS[window]
    m = minutes if minutes >= 5 * 60 else minutes + 24 * 60
    return lo <= m < hi
