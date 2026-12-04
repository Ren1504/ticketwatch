"""Builds alert messages and sends them on the channels the user picked for that kind of alert."""

from __future__ import annotations

import logging
from datetime import datetime

from ticketwatch.models import KIND_OPEN, KIND_SCREEN, KIND_SHOWTIME, KIND_THEATRE, SITE_NAMES
from ticketwatch.notify import channels

log = logging.getLogger(__name__)

ALL_CHANNEL_NAMES = {"alarm": "Full-screen alarm", "toast": "Windows notification", "push": "Phone push",
                     "email": "Email"}
# Phone push and email are built but held back for a later version. Add them here to switch them on.
ENABLED_CHANNELS = ("alarm", "toast")
CHANNEL_NAMES = {c: ALL_CHANNEL_NAMES[c] for c in ENABLED_CHANNELS}
KIND_LABELS = {KIND_OPEN: "Booking open", KIND_THEATRE: "New theatre", KIND_SCREEN: "New screen",
               KIND_SHOWTIME: "New showtime"}


def pretty_date(date: str) -> str:
    return datetime.strptime(date, "%Y%m%d").strftime("%a %d %b")


def pretty_time(hhmm: str) -> str:
    return datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0")


def _times(shows: list[dict], limit: int = 6) -> str:
    ts = [pretty_time(s["time"]) for s in shows]
    return ", ".join(ts[:limit]) + (f" +{len(ts) - limit} more" if len(ts) > limit else "")


def compose(event: dict, watch: dict, site: str, date: str, url: str) -> dict:
    """An alert record (also what the UI lists) from a diff event."""
    movie, when, site_name = watch["movie"]["title"], pretty_date(date), SITE_NAMES.get(site, site)
    kind = event["kind"]
    shows = event.get("shows", [])
    fmt = next((s.get("screen") or s.get("format") for s in shows if s.get("screen") or s.get("format")), "")
    if kind == KIND_OPEN:
        names = [t["theatre"] for t in event["theatres"]]
        title = f"Booking OPEN: {movie} · {when}"
        body = (f"{len(names)} theatre(s) on {site_name}:\n" + "\n".join(f"• {n}" for n in names[:8])
                + (f"\n+{len(names) - 8} more" if len(names) > 8 else "")) if names else \
            f"Shows are now listed on {site_name}."
        theatre, detail = "", f"{len(names)} theatres in {watch['city']['name']}"
    elif kind == KIND_THEATRE:
        title = f"New theatre: {event['theatre']}"
        body = f"{movie} · {when}\n{len(shows)} show(s): {_times(shows)}" + (f" · {fmt}" if fmt else "")
        theatre, detail = event["theatre"], body.split("\n", 1)[1]
    elif kind == KIND_SCREEN:
        title = f"{event['theatre']} added a screen"
        body = f"{movie} · {when}\n{event['screen']}: {_times(shows)}"
        theatre, detail = event["theatre"], body.split("\n", 1)[1]
    else:
        title = f"New show at {event['theatre']}"
        body = f"{movie} · {when}\n{_times(shows)}" + (f" · {fmt}" if fmt else "")
        theatre, detail = event["theatre"], body.split("\n", 1)[1]
    return {"kind": kind, "label": KIND_LABELS[kind], "watch_id": watch["id"], "movie": movie, "site": site,
            "site_name": site_name, "date": date, "date_label": when, "theatre": theatre, "title": title,
            "body": body, "detail": detail, "url": url, "times": [s["time"] for s in shows], "shows": shows}


class Notifier:
    def __init__(self, store, show_alarm=None):
        self.store = store
        self.show_alarm = show_alarm  # callable(alert) set by the app; opens the full-screen alarm

    def dispatch(self, alert: dict) -> list[str]:
        """Send on every channel enabled for this kind. Returns the channels that worked."""
        s = self.store.settings
        wanted = [c for c, on in s["matrix"].get(alert["kind"], {}).items() if on and c in ENABLED_CHANNELS]
        sent = []
        for ch in wanted:
            try:
                if self.send(ch, alert):
                    sent.append(ch)
            except Exception as e:  # one failing channel mustn't stop the others
                log.warning("%s failed: %s", ch, e)
        return sent

    def send(self, channel: str, alert: dict) -> bool:
        """True if sent; False if the channel isn't set up."""
        s = self.store.settings
        title, body, link = alert["title"], alert["body"], alert.get("url")
        if channel == "alarm":
            if not self.show_alarm:
                return False
            self.show_alarm(alert)
            return True
        if channel == "toast":
            channels.toast(title, body, link, f"Open {alert.get('site_name') or 'site'}")
            return True
        if channel == "push":
            done = False
            if s["ntfy"].get("topic"):
                channels.ntfy(s["ntfy"], title, body, link)
                done = True
            if s["telegram"].get("bot_token") and s["telegram"].get("chat_id"):
                channels.telegram(s["telegram"], title, body, link)
                done = True
            return done
        if channel == "email":
            e = s["email"]
            if not (e.get("to") and e.get("host")):
                return False
            channels.email(e, title, body, link)
            return True
        raise ValueError(channel)

    def test(self, channel: str) -> str:
        alert = {"kind": KIND_SCREEN, "label": "Test", "title": "Test: Sathyam added a screen",
                 "body": "This is what a TicketWatch alert looks like.\nPress Esc or Dismiss to close.",
                 "url": "https://in.bookmyshow.com/", "site_name": "BookMyShow", "movie": "Test movie",
                 "date_label": datetime.now().strftime("%a %d %b"), "theatre": "Test theatre", "shows": []}
        if channel not in ENABLED_CHANNELS:
            raise RuntimeError("That alert type isn't available in this version.")
        if not self.send(channel, alert):
            setup = {"push": "Add an ntfy topic or a Telegram bot first.",
                     "email": "Fill in the address and mail server first.",
                     "alarm": "The alarm isn't available right now."}
            raise RuntimeError(setup.get(channel, "Not set up."))
        return f"Sent a test {CHANNEL_NAMES[channel].lower()}."
