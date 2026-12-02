"""
BookMyShow new-theatre alert.

Watches a movie's "Book tickets" page on BookMyShow and notifies you
(Telegram and/or ntfy) when a theatre appears that wasn't listed before,
including the moment booking first opens in your city.

Usage:
    python bms_alert.py                 # run forever, checking every N minutes
    python bms_alert.py --once          # single check (good for cron / Task Scheduler)
    python bms_alert.py --test-notify   # send a test notification and exit
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "state.json"
PROFILE_DIR = HERE / ".browser-profile"

# ---------------------------------------------------------------- config / urls

def load_config(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


DATE_RE = re.compile(r"/(\d{8})/?$")


def page_date(url: str) -> str | None:
    m = DATE_RE.search(url.split("?")[0].split("#")[0].rstrip("/") )
    return m.group(1) if m else None


def url_for_date(base_url: str, date: str) -> str:
    """Swap (or append) the YYYYMMDD path segment, keeping any ?query (e.g. language=english)."""
    path, sep, query = base_url.partition("?")
    path = path.rstrip("/")
    path = DATE_RE.sub(f"/{date}", path) if DATE_RE.search(path) else f"{path}/{date}"
    return path + (sep + query if sep else "")


def dates_to_watch(cfg: dict) -> list[str]:
    movie = cfg["movie"]
    if movie.get("dates"):
        return [str(d) for d in movie["dates"]]
    days = int(movie.get("days_ahead", 3))
    today = datetime.now().date()
    return [(today + timedelta(days=i)).strftime("%Y%m%d") for i in range(days)]


# ---------------------------------------------------------------- extraction

NAME_KEY = re.compile(r"^venue_?name$", re.I)


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().lower()


def walk_for_venues(obj, out: dict[str, str]) -> None:
    """Recursively find dicts that carry a venue name (e.g. 'VenueName', 'venueName')."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and v.strip() and NAME_KEY.match(k):
                out.setdefault(norm(v), v.strip())
        for v in obj.values():
            walk_for_venues(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_for_venues(v, out)


INLINE_STATE = re.compile(r"=\s*(\{.*\})\s*;?\s*$", re.S)


def parse_inline_json(text: str) -> list:
    """Pull JSON out of <script> tags like `window.__INITIAL_STATE__ = {...}`."""
    text = (text or "").strip()
    if not text or "venue" not in text.lower():
        return []
    candidates = [text]
    m = INLINE_STATE.search(text)
    if m:
        candidates.append(m.group(1))
    found = []
    for c in candidates:
        try:
            found.append(json.loads(c))
        except (json.JSONDecodeError, ValueError):
            pass
    return found


def extract_venues(json_blobs: list, link_texts: list[str]) -> dict[str, str]:
    """Return {normalised_name: display_name} from network JSON + page links."""
    out: dict[str, str] = {}
    for blob in json_blobs:
        walk_for_venues(blob, out)
    for t in link_texts:
        line = (t or "").strip().splitlines()[0].strip() if (t or "").strip() else ""
        if 3 <= len(line) <= 120:
            out.setdefault(norm(line), line)
    return out


VENUE_CARD = re.compile(
    r'"type":"venue-card","additionalData":\{"venueCode":"([^"]+)"[^{}]*?"venueName":"((?:[^"\\]|\\.)*)"'
)


def extract_venue_cards(html: str) -> dict[str, str]:
    """Theatres listed with shows on the page: {venueCode: venueName}.

    BookMyShow embeds the showtimes list as JSON (window.__INITIAL_STATE__), one
    "venue-card" per theatre. Only these count: the page also carries footer/SEO
    lists of cinemas that are NOT showing the film.
    """
    out: dict[str, str] = {}
    for code, raw in VENUE_CARD.findall(html):
        try:
            name = json.loads(f'"{raw}"')
        except json.JSONDecodeError:
            name = raw
        out.setdefault(code.lower(), name.strip())
    return out


def apply_filter(venues: dict[str, str], patterns: list[str]) -> dict[str, str]:
    if not patterns:
        return venues
    pats = [p.lower() for p in patterns]
    return {k: v for k, v in venues.items() if any(p in k for p in pats)}


# ---------------------------------------------------------------- fetching

class Blocked(Exception):
    pass


def fetch_page(page, url: str) -> tuple[str, dict[str, str]]:
    """Load a buytickets page in a real browser. Returns (status, venues).

    status is "open" (booking page loaded) or "not_open" (BMS redirected away,
    which is what happens before booking opens for that date/city).
    """
    responses = []

    def handler(r):
        responses.append(r)

    page.on("response", handler)
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        try:
            page.wait_for_load_state("networkidle", timeout=20_000)
        except Exception:
            pass
        page.wait_for_timeout(2_000)  # let late XHRs land

        title = (page.title() or "").lower()
        if (resp and resp.status in (403, 429)) or "access denied" in title or "just a moment" in title:
            raise Blocked(f"BookMyShow blocked the request (status {resp.status if resp else '?'})")

        # BookMyShow redirects dates it doesn't offer yet back to an earlier date.
        final_date = page_date(page.url)
        if "/buytickets/" not in page.url or (page_date(url) and final_date != page_date(url)):
            return "not_open", {}

        main_text = ""
        try:
            main_text = page.inner_text("main", timeout=5_000).lower()
        except Exception:
            pass
        if "no shows available" in main_text or "couldn't find anything" in main_text:
            return "not_open", {}

        venues = extract_venue_cards(page.content())
        if not venues:
            # Page says the date is open but the list couldn't be read: report it, don't guess.
            return "open_unreadable", {}
        return "open", venues
    finally:
        page.remove_listener("response", handler)


# ---------------------------------------------------------------- notifications

def _post(url: str, data: bytes, headers: dict | None = None) -> None:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def make_siren(path: Path) -> None:
    """Write a short rising/falling beep pattern as a WAV that the alarm loops."""
    import math
    import struct
    import wave

    sr = 22050
    frames = bytearray()
    for freq in (880, 1175, 1568, 1175):
        n = int(sr * 0.16)
        for k in range(n):
            env = min(1.0, k / 200, (n - k) / 200)  # soften clicks
            frames += struct.pack("<h", int(20000 * env * math.sin(2 * math.pi * freq * k / sr)))
    frames += b"\x00\x00" * int(sr * 0.2)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(frames))


def siren_pcm(sr: int = 48000) -> bytes:
    """Stereo 16-bit siren: four rising/falling beeps then a short gap."""
    import math
    import struct

    out = bytearray()
    for freq in (880, 1175, 1568, 1175):
        n = int(sr * 0.16)
        for k in range(n):
            env = min(1.0, k / 200, (n - k) / 200)
            v = struct.pack("<h", int(20000 * env * math.sin(2 * math.pi * freq * k / sr)))
            out += v + v
    out += b"\x00" * 4 * int(sr * 0.2)
    return bytes(out)


def find_output_device(sd, wanted: str):
    """Index of the first output device whose name contains `wanted` (MME preferred)."""
    if not wanted:
        return None
    apis = sd.query_hostapis()
    order = {"MME": 0, "Windows DirectSound": 1, "Windows WASAPI": 2}
    cands = [
        (i, d) for i, d in enumerate(sd.query_devices())
        if d["max_output_channels"] > 0 and wanted.lower() in d["name"].lower()
    ]
    cands.sort(key=lambda c: order.get(apis[c[1]["hostapi"]]["name"], 9))
    return cands[0][0] if cands else None


def describe_audio(cfg: dict) -> str:
    wanted = cfg.get("alert", {}).get("audio_device", "")
    try:
        import sounddevice as sd
    except Exception:
        return "default speakers (sounddevice not installed)"
    idx = find_output_device(sd, wanted)
    if idx is None:
        names = sorted({d["name"] for d in sd.query_devices() if d["max_output_channels"] > 0})
        note = f"no output device matching '{wanted}'" if wanted else "audio_device not set"
        return f"default speakers ({note}). Available: " + " | ".join(names)
    return sd.query_devices(idx)["name"]


def run_alarm_windows(json_path: str, cfg: dict) -> None:
    import subprocess

    alert = cfg.get("alert", {})
    ps = subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA",
         "-WindowStyle", "Hidden", "-File", str(HERE / "alarm.ps1"),
         "-Json", json_path, "-Screen", str(alert.get("display", "secondary"))],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    started = time.time()

    def ringing() -> bool:
        return ps.poll() is None and time.time() - started < 300  # up to 5 min

    try:
        import sounddevice as sd
        dev = find_output_device(sd, alert.get("audio_device", ""))
        pcm = siren_pcm()
        with sd.RawOutputStream(samplerate=48000, channels=2, dtype="int16", device=dev) as stream:
            while ringing():
                stream.write(pcm)
    except Exception as e:  # fall back to the default Windows sound device
        print(f"Chosen speakers failed ({e}); using default speakers")
        import winsound
        wav = HERE / "siren.wav"
        if not wav.exists():
            make_siren(wav)
        winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
        while ringing():
            time.sleep(0.3)
        winsound.PlaySound(None, 0)


def show_big_alert(title: str, body: str, link: str | None) -> None:
    """Launch the full-screen alarm in its own process so watching continues."""
    import subprocess
    import tempfile

    fd, path = tempfile.mkstemp(prefix="bms_alert_", suffix=".json")
    with open(fd, "w", encoding="utf-8") as f:
        json.dump({"title": title, "body": body, "link": link}, f, ensure_ascii=False)

    if sys.platform == "win32":
        # Windows: helper process shows the PowerShell window on the chosen monitor
        # and plays the siren on the chosen speakers until the window is closed.
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--alarm-win", path],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return

    subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--alarm", path],
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def run_alarm(path: str) -> None:
    """Full-screen, flashing, always-on-top alarm with a looping sound."""
    import threading
    import tkinter as tk
    import webbrowser

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        Path(path).unlink()
    except OSError:
        pass

    stop = threading.Event()

    def siren():
        started = time.time()
        try:
            import winsound
            while not stop.is_set() and time.time() - started < 300:  # sound for up to 5 min
                for freq in (880, 1175, 1568, 1175):
                    if stop.is_set():
                        return
                    winsound.Beep(freq, 160)
                time.sleep(0.2)
        except ImportError:  # not Windows
            while not stop.is_set() and time.time() - started < 300:
                print("\a", end="", flush=True)
                time.sleep(1)

    threading.Thread(target=siren, daemon=True).start()

    root = tk.Tk()
    root.title("BookMyShow alert")
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)

    palettes = [("#d90429", "#ffffff"), ("#ffd60a", "#000000")]
    frame = tk.Frame(root)
    frame.pack(expand=True, fill="both")
    title_lbl = tk.Label(frame, text="🎬 " + data["title"], font=("Segoe UI", 54, "bold"),
                         wraplength=root.winfo_screenwidth() - 120, justify="center")
    title_lbl.pack(pady=(90, 30))
    body_lbl = tk.Label(frame, text=data["body"], font=("Segoe UI", 30),
                        wraplength=root.winfo_screenwidth() - 160, justify="left")
    body_lbl.pack(pady=10)
    btns = tk.Frame(frame)
    btns.pack(pady=50)

    def close(_=None):
        stop.set()
        root.destroy()

    def open_bms():
        if data.get("link"):
            webbrowser.open(data["link"])
        close()

    tk.Button(btns, text="OPEN BOOKMYSHOW", font=("Segoe UI", 26, "bold"), bg="#000000",
              fg="#ffffff", padx=30, pady=12, command=open_bms).pack(side="left", padx=25)
    tk.Button(btns, text="Dismiss", font=("Segoe UI", 22), padx=24, pady=10,
              command=close).pack(side="left", padx=25)
    hint = tk.Label(frame, text="Esc to dismiss", font=("Segoe UI", 14))
    hint.pack(side="bottom", pady=20)
    root.bind("<Escape>", close)

    tick = {"i": 0}

    def flash():
        bg, fg = palettes[tick["i"] % 2]
        tick["i"] += 1
        for w in (root, frame, btns, title_lbl, body_lbl, hint):
            w.configure(bg=bg)
        for w in (title_lbl, body_lbl, hint):
            w.configure(fg=fg)
        root.lift()
        root.attributes("-topmost", True)
        root.after(450, flash)

    flash()
    root.after(200, root.focus_force)
    root.mainloop()


def notify(cfg: dict, title: str, body: str, link: str | None = None, big: bool = True) -> None:
    print(f"\a\n[{datetime.now():%H:%M:%S}] 🔔 {title}\n{body}\n{link or ''}\n")
    if big and cfg.get("alert", {}).get("fullscreen", True):
        try:
            show_big_alert(title, body, link)
        except Exception as e:
            print(f"  ! Full-screen alert failed: {e}")
    n = cfg.get("notify", {})

    tg = n.get("telegram", {})
    if tg.get("bot_token") and tg.get("chat_id"):
        text = f"🎬 {title}\n\n{body}" + (f"\n\n{link}" if link else "")
        try:
            _post(
                f"https://api.telegram.org/bot{tg['bot_token']}/sendMessage",
                urllib.parse.urlencode({"chat_id": tg["chat_id"], "text": text}).encode(),
            )
        except Exception as e:
            print(f"  ! Telegram failed: {e}")

    nt = n.get("ntfy", {})
    if nt.get("topic"):
        server = nt.get("server", "https://ntfy.sh").rstrip("/")
        headers = {"Title": title.encode("ascii", "ignore").decode() or "BMS alert",
                   "Priority": "high", "Tags": "movie_camera"}
        if link:
            headers["Click"] = link
        try:
            _post(f"{server}/{nt['topic']}", body.encode("utf-8"), headers)
        except Exception as e:
            print(f"  ! ntfy failed: {e}")


# ---------------------------------------------------------------- state / diff

def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def diff(prev: dict | None, status: str, venues: dict[str, str]) -> tuple[str, list[str]]:
    """Decide what to tell the user. Returns (event, new_names).

    event: "baseline" (first ever check), "opened" (booking just opened),
           "new" (new theatres added), or "" (nothing to report).
    """
    if prev is None:
        return "baseline", sorted(venues.values())
    prev_keys = set(prev.get("venues", {}))
    new = [venues[k] for k in venues if k not in prev_keys]
    if status == "open" and prev.get("status") != "open":
        return "opened", sorted(venues.values())
    if new:
        return "new", sorted(new)
    return "", []


# ---------------------------------------------------------------- main loop

def check_once(cfg: dict, page) -> None:
    movie = cfg["movie"]
    label = movie.get("name") or "your movie"
    patterns = cfg.get("watch", {}).get("only_venues_matching", [])
    state = load_state()

    for date in dates_to_watch(cfg):
        url = url_for_date(movie["url"], date)
        pretty = datetime.strptime(date, "%Y%m%d").strftime("%a %d %b")
        try:
            status, venues = fetch_page(page, url)
        except Blocked as e:
            print(f"[{datetime.now():%H:%M:%S}] {pretty}: {e} - will retry next round")
            continue
        except Exception as e:
            print(f"[{datetime.now():%H:%M:%S}] {pretty}: error {type(e).__name__}: {e}")
            continue

        if status == "open_unreadable":
            print(f"[{datetime.now():%H:%M:%S}] {pretty}: page is open but the theatre list "
                  "couldn't be read (BookMyShow may have changed the page). Will retry.")
            continue

        venues = apply_filter(venues, patterns)
        prev = state.get(date)
        event, names = diff(prev, status, venues)
        listing = "\n".join(f"• {n}" for n in names)

        if event == "baseline":
            msg = (f"{len(names)} theatre(s) listed now:\n{listing}" if names
                   else "Booking isn't open yet. I'll tell you when it opens.")
            # Just a confirmation it's working: console + phone only, no full-screen alarm.
            notify(cfg, f"Watching {label} – {pretty}", msg, url, big=False)
        elif event == "opened":
            notify(cfg, f"Booking OPEN: {label} – {pretty}",
                   listing or "Shows are now listed for this date. Open BookMyShow to see theatres.", url)
        elif event == "new":
            notify(cfg, f"New theatre for {label} – {pretty}", listing, url)
        else:
            print(f"[{datetime.now():%H:%M:%S}] {pretty}: {status}, {len(venues)} theatre(s), no change")

        # Keep theatres we've seen even if they briefly vanish (sold out / glitch),
        # so they don't re-trigger an alert when they come back.
        merged = dict((prev or {}).get("venues", {}))
        merged.update(venues)
        state[date] = {"status": status, "venues": merged, "checked": datetime.now().isoformat()}
        save_state(state)

        time.sleep(random.uniform(3, 8))  # be gentle between dates


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--once", action="store_true", help="check once and exit")
    ap.add_argument("--test-notify", action="store_true", help="send a test notification and exit")
    ap.add_argument("--alarm", help=argparse.SUPPRESS)      # internal: tkinter alarm (non-Windows)
    ap.add_argument("--alarm-win", help=argparse.SUPPRESS)  # internal: Windows alarm + sound
    args = ap.parse_args()

    if args.alarm:
        run_alarm(args.alarm)
        return

    cfg = load_config(Path(args.config))

    if args.alarm_win:
        run_alarm_windows(args.alarm_win, cfg)
        return

    alert_cfg = cfg.get("alert", {})
    print(f"Alarm screen: {alert_cfg.get('display', 'secondary')} monitor")
    print(f"Alarm sound:  {describe_audio(cfg)}")

    if args.test_notify:
        notify(cfg, "TEST: New theatre for Avengers: Doomsday",
               "• This is what the real alert will look like\n• Press Esc or Dismiss to close",
               "https://in.bookmyshow.com/")
        return

    from playwright.sync_api import sync_playwright

    watch = cfg.get("watch", {})
    interval = float(watch.get("interval_minutes", 5)) * 60
    headless = bool(watch.get("headless", True))
    channel = watch.get("browser_channel") or None   # e.g. "msedge" or "chrome"
    browser_args = ["--disable-blink-features=AutomationControlled"]
    if not headless and watch.get("hide_window", True):
        browser_args.append("--window-position=-32000,-32000")  # real window, parked off-screen

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR / (channel or "chromium")),
            headless=headless,
            channel=channel,
            args=browser_args,
            ignore_default_args=["--enable-automation"],
            viewport={"width": 1366, "height": 900},
            locale="en-IN",
            timezone_id="Asia/Kolkata",
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            while True:
                check_once(cfg, page)
                if args.once:
                    break
                wait = interval * random.uniform(0.85, 1.15)
                print(f"   next check in {wait/60:.1f} min (Ctrl+C to stop)")
                time.sleep(wait)
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            ctx.close()


if __name__ == "__main__":
    sys.exit(main())
